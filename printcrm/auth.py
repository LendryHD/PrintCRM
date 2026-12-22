"""Password login, revocable sessions, second factor and access control."""

import hashlib
import re
import secrets
import time

import pyotp
import segno
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask import Blueprint, abort, current_app, g, jsonify, request

from .db import body, boolean, cipher, db, existing, field, one, transaction

api = Blueprint("auth", __name__, url_prefix="/api")
roles = {
    "viewer": [],
    "operator": ["edit", "upload"],
    "manager": ["edit", "upload", "delete"],
    "admin": ["edit", "upload", "delete", "admin"],
}
hasher = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)
dummy = hasher.hash(secrets.token_hex(24))
SESSION_LIFE = 12 * 3600


def password_hash(value):
    if not 12 <= len(value) <= 256 or not value.strip():
        abort(400, "Пароль должен содержать от 12 до 256 символов")
    return hasher.hash(value)


def admin_password(reset=False):
    """Called only by the local CLI. Never publish a default password."""
    with transaction() as conn:
        if not reset and one("SELECT 1 FROM users"):
            return
        temporary = secrets.token_urlsafe(18)
        conn.execute(
            """INSERT INTO users(login,name,password,role,permissions)
                     VALUES('admin','Администратор',?,'admin',?)
                     ON CONFLICT(login) DO UPDATE SET password=excluded.password,role='admin',
                     permissions=excluded.permissions,active=1,change_password=1,require_totp=0,
                     secret=NULL,last_step=-1""",
            (password_hash(temporary), ",".join(roles["admin"])),
        )
        if reset:
            conn.execute("UPDATE users SET yandex_id=NULL WHERE login='admin'")
            conn.execute(
                "DELETE FROM yandex_flows WHERE second_factor=(SELECT id FROM users WHERE login='admin')"
            )
        conn.execute("DELETE FROM sessions WHERE user_id=(SELECT id FROM users WHERE login='admin')")
        conn.execute("DELETE FROM failures WHERE login='admin'")
        return temporary


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def public(user):
    result = {
        k: user[k] for k in ("id", "login", "name", "role", "active", "require_totp", "change_password")
    }
    result["permissions"] = list(filter(None, user["permissions"].split(",")))
    result["totp"] = bool(user["secret"])
    result["yandex_linked"] = bool(user["yandex_id"])
    return result


def authenticate():
    g.token = digest(request.cookies.get("printcrm", ""))
    g.user = one(
        """SELECT u.* FROM users u JOIN sessions s ON u.id=s.user_id
                 WHERE s.token=? AND s.expires>? AND u.active=1""",
        g.token,
        time.time(),
    )
    if not g.user:
        abort(401, "Войдите в систему")
    if request.endpoint in ("auth.me", "auth.logout", "auth.password"):
        return
    if g.user["change_password"]:
        abort(403, "Замените временный пароль")
    if (
        g.user["require_totp"]
        and not g.user["secret"]
        and request.endpoint not in ("auth.setup", "auth.enable")
    ):
        abort(403, "Сначала настройте второй фактор")


def require(permission):
    if permission not in g.user["permissions"].split(","):
        abort(403, "Недостаточно прав")


def rate(login):
    now = int(time.time())
    ip = request.remote_addr or ""
    with transaction() as conn:
        conn.execute("DELETE FROM failures WHERE ts<?", (now - 600,))
        conn.execute("DELETE FROM sessions WHERE expires<?", (now,))
        if (
            one("SELECT count(*) FROM failures WHERE login=?", login)[0] >= 10
            or one("SELECT count(*) FROM failures WHERE ip=?", ip)[0] >= 60
        ):
            abort(429, "Слишком много попыток. Повторите через 10 минут.")
        return conn.execute("INSERT INTO failures VALUES(?,?,?)", (login, ip, now)).lastrowid


def verify_password(user, password):
    try:
        hasher.verify(user["password"] if user else dummy, password)
    except VerifyMismatchError:
        abort(400, "Неправильный логин или пароль")
    if not user or not user["active"]:
        abort(400, "Неправильный логин или пароль")


def verify_code(encrypted, code, last=-1):
    totp = pyotp.TOTP(cipher().decrypt(encrypted).decode())
    step = int(time.time()) // totp.interval
    for candidate in (step, step - 1, step + 1):
        if candidate > last and totp.verify(code, for_time=candidate * totp.interval):
            return candidate
    abort(400, "Неверный или уже использованный код. Дождитесь следующего кода.")


def session_response(user, attempt, via_yandex=False):
    token = secrets.token_urlsafe(32)
    conn = db()
    if attempt is not None:
        conn.execute("DELETE FROM failures WHERE rowid=?", (attempt,))
    conn.execute("DELETE FROM sessions WHERE token=?", (digest(request.cookies.get("printcrm", "")),))
    conn.execute(
        "INSERT INTO sessions(token,user_id,expires,via_yandex) VALUES (?,?,?,?)",
        (digest(token), user["id"], int(time.time()) + SESSION_LIFE, via_yandex),
    )
    response = jsonify(public(user))
    response.set_cookie(
        "printcrm",
        token,
        httponly=True,
        samesite="Lax",
        secure=current_app.config["SECURE"] or request.is_secure,
        max_age=SESSION_LIFE,
    )
    return response


@api.post("/login")
def login():
    data = body()
    name = field(data, "login", 64, True).casefold()
    attempt = rate(name)
    user = one("SELECT * FROM users WHERE login=?", name)
    verify_password(user, field(data, "password", 256, True, False))
    with transaction() as conn:
        fresh = existing("users", user["id"])
        if fresh != user:
            abort(409, "Повторите вход")
        if user["secret"]:
            code = field(data, "code", 12)
            if not code:
                conn.execute("DELETE FROM failures WHERE rowid=?", (attempt,))
                return {"need_totp": True}
            step = verify_code(user["secret"], code, user["last_step"])
            conn.execute("UPDATE users SET last_step=? WHERE id=?", (step, user["id"]))
        return session_response(user, attempt)


@api.post("/logout")
def logout():
    db().execute("DELETE FROM sessions WHERE token=?", (g.token,))
    response = jsonify(ok=True)
    response.delete_cookie("printcrm")
    return response


@api.get("/me")
def me():
    return dict(public(g.user), roles=roles, file_limit=current_app.config["FILE_LIMIT"])


def reconfirm(data):
    attempt = rate(g.user["login"])
    verify_password(g.user, field(data, "password", 256, True, False))
    return attempt


def check_session():
    if not one("SELECT 1 FROM sessions WHERE token=?", g.token):
        abort(401, "Войдите снова")


def rotate(attempt):
    db().execute("DELETE FROM sessions WHERE user_id=?", (g.user["id"],))
    return session_response(existing("users", g.user["id"]), attempt)


@api.post("/password")
def password():
    data = body()
    attempt = reconfirm(data)
    new = field(data, "new", 256, True, False)
    if new == data["password"]:
        abort(400, "Выберите новый пароль")
    hashed = password_hash(new)
    with transaction() as conn:
        check_session()
        conn.execute("UPDATE users SET password=?, change_password=0 WHERE id=?", (hashed, g.user["id"]))
        return rotate(attempt)


@api.post("/totp/setup")
def setup():
    if g.user["secret"]:
        abort(409, "Второй фактор уже включён")
    attempt = reconfirm(body())
    secret = pyotp.random_base32()
    uri = pyotp.TOTP(secret).provisioning_uri(
        name=g.user["login"], issuer_name=one("SELECT crm_name FROM settings")[0].replace(":", "–")
    )
    with transaction() as conn:
        check_session()
        conn.execute(
            "UPDATE sessions SET pending=?,pending_until=? WHERE token=?",
            (cipher().encrypt(secret.encode()), int(time.time()) + 600, g.token),
        )
        conn.execute("DELETE FROM failures WHERE rowid=?", (attempt,))
    return {"key": secret, "qr": segno.make_qr(uri).png_data_uri(scale=5)}


@api.post("/totp/enable")
def enable():
    code = field(body(), "code", 12, True)
    attempt = rate(g.user["login"])
    with transaction() as conn:
        row = one("SELECT pending FROM sessions WHERE token=? AND pending_until>?", g.token, time.time())
        if not row or g.user["secret"]:
            abort(400, "Начните настройку заново")
        step = verify_code(row["pending"], code)
        conn.execute(
            "UPDATE users SET secret=?, last_step=? WHERE id=?", (row["pending"], step, g.user["id"])
        )
        return rotate(attempt)


@api.post("/totp/disable")
def disable():
    if not g.user["secret"] or g.user["require_totp"]:
        abort(403, "Нельзя отключить второй фактор")
    data = body()
    attempt = reconfirm(data)
    with transaction() as conn:
        check_session()
        user = existing("users", g.user["id"])
        verify_code(user["secret"], field(data, "code", 12, True), user["last_step"])
        conn.execute("UPDATE users SET secret=NULL, last_step=-1 WHERE id=?", (user["id"],))
        return rotate(attempt)


@api.get("/users")
def users():
    require("admin")
    return [public(u) for u in db().execute("SELECT * FROM users ORDER BY name")]


@api.post("/users")
@api.put("/users/<int:uid>")
def save_user(uid=None):
    require("admin")
    if uid == g.user["id"]:
        abort(400, "Свою учётную запись меняйте в профиле")
    data = body()
    name = field(data, "name", 100, True)
    role = field(data, "role", 20, True)
    if role not in roles:
        abort(400, "Неизвестная роль")
    perms = roles[role] if role == "admin" else data.get("permissions", roles[role])
    if role != "admin" and (not isinstance(perms, list) or any(p not in roles["manager"] for p in perms)):
        abort(400, "Некорректные права")
    active = boolean(data, "active", True)
    required = boolean(data, "require_totp")
    values = (name, role, ",".join(sorted(set(perms))), active, required)
    value = field(data, "password", 256, not uid, False)
    hashed = password_hash(value) if value else None
    with transaction() as conn:
        check_session()
        if uid:
            user = existing("users", uid)
            if user["login"] == "admin" and (role != "admin" or not active):
                abort(400, "Основной администратор должен оставаться активным")
            conn.execute(
                """UPDATE users SET name=?,role=?,permissions=?,active=?,require_totp=?
                          WHERE id=?""",
                (*values, uid),
            )
            if hashed:
                conn.execute(
                    "UPDATE users SET password=?,change_password=1,yandex_id=NULL WHERE id=?", (hashed, uid)
                )
            if boolean(data, "reset_yandex"):
                conn.execute("UPDATE users SET yandex_id=NULL WHERE id=?", (uid,))
            conn.execute("DELETE FROM yandex_flows WHERE second_factor=?", (uid,))
            if boolean(data, "reset_totp"):
                conn.execute("UPDATE users SET secret=NULL,last_step=-1 WHERE id=?", (uid,))
            conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        else:
            login = field(data, "login", 64, True).casefold()
            if not re.fullmatch(r"[\w.@-]{2,64}", login):
                abort(400, "Логин должен содержать от 2 до 64 букв, цифр или знаков . @ _ -")
            if one("SELECT 1 FROM users WHERE login=?", login):
                abort(409, "Логин занят")
            uid = conn.execute(
                """INSERT INTO users(name,role,permissions,active,require_totp,login,password)
                                VALUES(?,?,?,?,?,?,?)""",
                (*values, login, hashed),
            ).lastrowid
    return public(existing("users", uid))
