"""Yandex ID authorization code flow with PKCE and explicit account linking."""

import base64
import hashlib
import json
import re
import secrets
import sqlite3
import time
from urllib.parse import urlencode, urlsplit

import urllib3
from flask import Blueprint, abort, current_app, g, jsonify, redirect, request

from . import auth
from .db import body, boolean, existing, field, one, transaction

api = Blueprint("yandex", __name__)
CALLBACK = "/auth/yandex/callback"
COOKIE = "yandex_flow"
LIFETIME = 600
http = urllib3.PoolManager(
    timeout=urllib3.Timeout(connect=4, read=8), retries=False, cert_reqs="CERT_REQUIRED"
)


def settings():
    return dict(
        one("""SELECT yandex_enabled enabled,yandex_client client_id,
                      yandex_origin origin,yandex_version version FROM settings WHERE id=1""")
    )


def origin():
    scheme = "https" if current_app.config["SECURE"] or request.is_secure else "http"
    return scheme + "://" + request.host.lower()


def validate_origin(value):
    try:
        parts = urlsplit(value)
        port = parts.port
        hostname = parts.hostname
    except ValueError:
        abort(400, "Проверьте адрес CRM")
    if (
        not hostname
        or not re.fullmatch(r"[a-z0-9.-]+", hostname)
        or value != f"{parts.scheme}://{hostname}" + (f":{port}" if port else "")
    ):
        abort(400, "Укажите адрес CRM без пути, например https://print.example.ru")
    if parts.scheme != "https" and not (parts.scheme == "http" and hostname in ("localhost", "127.0.0.1")):
        abort(400, "Для Яндекс ID откройте CRM через HTTPS. HTTP допускается только на localhost.")


@api.route("/api/admin/yandex", methods=["GET", "PUT"])
def configure():
    auth.require("admin")
    if request.method == "PUT":
        data = body()
        enabled = boolean(data, "enabled")
        with transaction() as conn:
            auth.check_session()
            old = settings()
            if data.get("version") != old["version"]:
                abort(409, "Настройки уже изменились. Обновите страницу.")
            client = field(data, "client_id", 128) if "client_id" in data else old["client_id"]
            base = field(data, "origin", 300).lower().rstrip("/") if "origin" in data else old["origin"]
            if (enabled or client) and not re.fullmatch("[a-zA-Z0-9_-]{8,128}", client):
                abort(400, "Укажите Client ID приложения Яндекса")
            if base or enabled:
                validate_origin(base)
            conn.execute(
                """UPDATE settings SET yandex_enabled=?,yandex_client=?,yandex_origin=?,
                         yandex_version=yandex_version+1 WHERE id=1""",
                (enabled, client, base),
            )
            conn.execute("DELETE FROM yandex_flows")
            if not enabled or client != old["client_id"] or base != old["origin"]:
                conn.execute("DELETE FROM sessions WHERE via_yandex=1")
    return settings()


def usable(config):
    return config["enabled"] and config["origin"] == origin()


def flow_cookie(response, token, max_age=LIFETIME):
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="Lax",
        secure=current_app.config["SECURE"] or request.is_secure,
        max_age=max_age,
    )
    return response


def cookie_digest():
    return auth.digest(request.cookies.get(COOKIE, ""))


def begin(attempt=None):
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    token = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    now = int(time.time())
    with transaction() as conn:
        config = settings()
        if not usable(config):
            abort(403, "Вход через Яндекс на этом адресе отключён")
        if attempt is not None:
            auth.check_session()
            conn.execute("DELETE FROM failures WHERE rowid=?", (attempt,))
        conn.execute("DELETE FROM yandex_flows WHERE expires<=? OR token=?", (now, cookie_digest()))
        if one("SELECT COUNT(*) FROM yandex_flows")[0] >= 3000:
            abort(429, "Повторите попытку позже")
        conn.execute(
            """INSERT INTO yandex_flows(token,expires,state,verifier,version,session_id)
          VALUES (?,?,?,?,?,?)""",
            (
                auth.digest(token),
                now + LIFETIME,
                state,
                verifier,
                config["version"],
                g.token if attempt is not None else None,
            ),
        )
    params = {
        "response_type": "code",
        "client_id": config["client_id"],
        "redirect_uri": config["origin"] + CALLBACK,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "force_confirm": "yes",
    }
    return flow_cookie(jsonify(url="https://oauth.yandex.ru/authorize?" + urlencode(params)), token)


@api.post("/api/yandex/start")
def start():
    return begin()


@api.route("/api/yandex/link", methods=["POST", "DELETE"])
def link():
    attempt = auth.reconfirm(body())
    if request.method == "POST":
        if g.user["yandex_id"]:
            abort(409, "Сначала отключите прежнюю привязку")
        return begin(attempt)
    with transaction() as conn:
        auth.check_session()
        uid = g.user["id"]
        conn.execute("UPDATE users SET yandex_id=NULL WHERE id=?", (uid,))
        conn.execute(
            "DELETE FROM yandex_flows WHERE second_factor=? OR session_id IN (SELECT token FROM sessions WHERE user_id=?)",
            (uid, uid),
        )
        conn.execute("DELETE FROM sessions WHERE user_id=? AND via_yandex=1", (uid,))
        conn.execute("DELETE FROM failures WHERE rowid=?", (attempt,))
    return {"ok": True}


def request_json(method, url, **kwargs):
    response = http.request(method, url, redirect=False, **kwargs)
    if response.status != 200:
        raise ValueError("provider error")
    result = json.loads(response.data)
    if not isinstance(result, dict):
        raise TypeError("invalid response")
    return result


def exchange(code, client, verifier):
    # The provider accepts a PKCE verifier instead of an application secret.
    params = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": client,
        "code_verifier": verifier,
    }
    result = request_json(
        "POST",
        "https://oauth.yandex.ru/token",
        body=urlencode(params).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    token = result.get("access_token")
    if not isinstance(token, str) or not token:
        raise ValueError("missing access token")
    info = request_json(
        "GET", "https://login.yandex.ru/info?format=json", headers={"Authorization": "OAuth " + token}
    )
    uid = str(info.get("id", ""))
    if info.get("client_id") != client or not re.fullmatch(r"[0-9]{1,64}", uid):
        raise ValueError("wrong identity")
    return uid


def result(message):
    return flow_cookie(redirect("/?yandex=" + message, 303), "", 0)


def eligible(user):
    return (
        user
        and user["active"]
        and not user["change_password"]
        and (user["secret"] or not user["require_totp"])
    )


@api.get(CALLBACK)
def callback():
    with transaction() as conn:
        config = settings()
        flow = one(
            """SELECT * FROM yandex_flows WHERE token=? AND state=? AND expires>? AND version=?""",
            cookie_digest(),
            request.args.get("state", ""),
            time.time(),
            config["version"],
        )
        if not usable(config) or not flow:
            return redirect("/?yandex=expired", 303)
        conn.execute("DELETE FROM yandex_flows WHERE token=?", (flow["token"],))
    code = request.args.get("code", "")
    if not code or len(code) > 1024 or request.args.get("error"):
        return result("cancelled")
    try:
        uid = exchange(code, config["client_id"], flow["verifier"])
    except (TypeError, ValueError, urllib3.exceptions.HTTPError, OSError):
        return result("failed")
    with transaction() as conn:
        if settings() != config or time.time() >= flow["expires"]:
            return result("expired")
        if flow["session_id"]:
            if flow["session_id"] != auth.digest(request.cookies.get("printcrm", "")):
                return result("expired")
            user = one(
                """SELECT u.* FROM users u JOIN sessions s ON u.id=s.user_id
                 WHERE s.token=? AND s.expires>?""",
                flow["session_id"],
                time.time(),
            )
            if not eligible(user) or user["yandex_id"]:
                return result("expired")
            try:
                conn.execute("UPDATE users SET yandex_id=? WHERE id=?", (uid, user["id"]))
            except sqlite3.IntegrityError:
                return result("taken")
            conn.execute(
                "DELETE FROM yandex_flows WHERE session_id IN (SELECT token FROM sessions WHERE user_id=?)",
                (user["id"],),
            )
            return result("linked")
        user = one("SELECT * FROM users WHERE yandex_id=?", uid)
        if not eligible(user):
            return result("unknown")
        if user["secret"]:
            token = secrets.token_urlsafe(32)
            conn.execute(
                "INSERT INTO yandex_flows(token,expires,version,second_factor) VALUES(?,?,?,?)",
                (auth.digest(token), int(time.time()) + 180, config["version"], user["id"]),
            )
            return flow_cookie(redirect("/?yandex=totp", 303), token, 180)
        response = auth.session_response(user, None, via_yandex=True)
        response.status_code = 303
        response.headers["Location"] = "/"
        return flow_cookie(response, "", 0)


@api.post("/api/yandex/finish")
def finish():
    code = field(body(), "code", 12, True)
    matched = one(
        """SELECT u.login FROM users u JOIN yandex_flows f ON f.second_factor=u.id
                 WHERE f.token=? AND f.expires>?""",
        cookie_digest(),
        time.time(),
    )
    if not matched:
        abort(400, "Начните вход через Яндекс заново")
    attempt = auth.rate(matched["login"])
    with transaction() as conn:
        config = settings()
        flow = one(
            """SELECT * FROM yandex_flows WHERE token=? AND second_factor IS NOT NULL AND expires>? AND version=?""",
            cookie_digest(),
            time.time(),
            config["version"],
        )
        if not usable(config) or not flow:
            abort(400, "Начните вход через Яндекс заново")
        user = existing("users", flow["second_factor"])
        if not eligible(user) or not user["yandex_id"] or not user["secret"]:
            abort(400, "Войдите по паролю")
        step = auth.verify_code(user["secret"], code, user["last_step"])
        conn.execute("UPDATE users SET last_step=? WHERE id=?", (step, user["id"]))
        conn.execute("DELETE FROM yandex_flows WHERE token=?", (flow["token"],))
        return flow_cookie(auth.session_response(user, attempt, via_yandex=True), "", 0)
