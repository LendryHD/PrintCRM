"""Read-only, revocable links isolated from the visitor's account and cookies."""

import re
import secrets
from datetime import date

from cryptography.fernet import InvalidToken
from flask import Blueprint, Response, abort, current_app, jsonify, request
from markupsafe import escape
from werkzeug.exceptions import NotFound

from .access import check_post, check_project, descendants, project_list
from .assets import thumbnail
from .auth import digest, password_hash, rate, verify_password
from .db import body, boolean, cipher, db, existing, field, one, transaction
from .files import serve
from .identity import branding, index
from .posts import post_detail
from .records import log
from .work import day, job_detail, scoped_board

api = Blueprint("sharing", __name__)


def describe(link):
    if not link:
        return {"enabled": False}
    return {
        "enabled": True,
        "protected": bool(link["password"]),
        "expires": link["expires"],
        "download": bool(link["download"]),
        "token": cipher().decrypt(link["token"]).decode(),
        "subtree": bool(link["subtree"]),
        "attachments": bool(link["attachments"]),
    }


@api.route("/api/<kind>/<int:ident>/share", methods=["GET", "PUT", "DELETE"])
def manage(kind, ident):
    if kind == "projects":
        column = "project_id"
    elif kind == "posts":
        column = "post_id"
    else:
        abort(404)

    def authorize():
        if kind == "projects":
            check_project(ident, owner=True)
        else:
            check_post(ident, write=True)

    def current():
        return one(f"SELECT * FROM shares WHERE {column}=?", ident)

    if request.method in ("GET", "HEAD"):
        authorize()
        return describe(current())
    with transaction() as conn:
        authorize()
        if request.method == "DELETE":
            conn.execute(f"DELETE FROM shares WHERE {column}=?", (ident,))
            log(kind, ident, "Доступ по ссылке закрыт")
            return {"enabled": False}
        data = body()
        subtree = kind == "projects" and boolean(data, "subtree")
        files = kind == "posts" or boolean(data, "attachments")
        before = current()
        if before and not boolean(data, "rotate"):
            conn.execute(
                f"UPDATE shares SET subtree=?,attachments=? WHERE {column}=?", (subtree, files, ident)
            )
        else:
            token = secrets.token_urlsafe(32)
            conn.execute(f"DELETE FROM shares WHERE {column}=?", (ident,))
            conn.execute(
                f"INSERT INTO shares({column},digest,token,subtree,attachments) VALUES(?,?,?,?,?)",
                (ident, digest(token), cipher().encrypt(token.encode()), subtree, files),
            )
        password = field(data, "password", 256, strip=False)
        secret = before["password"] if before and not boolean(data, "clear_password") else None
        if password:
            secret = password_hash(password)
        expires = day(data, "expires") if "expires" in data else (before["expires"] if before else None)
        download = boolean(data, "download", bool(before["download"]) if before else True)
        conn.execute(
            f"UPDATE shares SET password=?,expires=?,download=? WHERE {column}=?",
            (secret, expires, download, ident),
        )
        log(kind, ident, "Изменены настройки ссылки")
        return describe(current())


def ticket(link):
    return digest(link["digest"] + link["password"]).encode()


def resolve(token, unlock=False):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", token):
        abort(404, "Ссылка недействительна")
    link = one("SELECT * FROM shares WHERE digest=?", digest(token))
    if not link or (link["expires"] and link["expires"] < date.today().isoformat()):
        abort(404, "Доступ по ссылке закрыт")
    if link["password"] and not unlock:
        try:
            if cipher().decrypt(request.cookies.get("view", "").encode(), ttl=3600) != ticket(link):
                raise InvalidToken
        except InvalidToken:
            abort(401, "Введите пароль ссылки")
    return link


def branch(link):
    pid = link["project_id"]
    if pid is None:
        abort(404)
    return descendants(pid) if link["subtree"] else {pid}


def shared_job(link, jid):
    job = existing("jobs", jid)
    if existing("sites", job["site_id"])["project_id"] not in branch(link):
        abort(404)


@api.post("/s/<token>/unlock")
def unlock(token):
    if request.headers.get("X-PrintCRM") != "1" or request.headers.get("Sec-Fetch-Site") == "cross-site":
        abort(403)
    link = resolve(token, True)
    if not link["password"]:
        abort(400)
    attempt = rate("share:" + link["digest"])
    verify_password({"password": link["password"], "active": 1}, field(body(), "password", 256, strip=False))
    db().execute("DELETE FROM failures WHERE rowid=?", (attempt,))
    response = jsonify(ok=True)
    response.set_cookie(
        "view",
        cipher().encrypt(ticket(link)).decode(),
        max_age=3600,
        httponly=True,
        secure=current_app.config["SECURE"],
        samesite="Lax",
        path="/s/" + token,
    )
    return response


@api.get("/s/<token>")
def landing(token):
    try:
        resolve(token, True)
    except NotFound:
        return (
            f"""<!doctype html><html lang="ru"><meta charset="utf-8">
              <meta name="viewport" content="width=device-width, initial-scale=1">
              <title>Доступ закрыт · {escape(branding()["name"])}</title><link rel="stylesheet" href="/static/style.css">
              <main class="loading"><section class="panel pad"><h1>Ссылка недоступна</h1>
              <p>Проверьте адрес или попросите владельца отправить новую ссылку.</p></section></main></html>""",
            404,
        )
    return index()


@api.get("/s/<token>/data")
def content(token):
    link = resolve(token)
    if link["post_id"]:
        return {"download": bool(link["download"]), "post": post_detail(link["post_id"], public=True)}
    ids = branch(link)
    return dict(
        scoped_board(ids, files=link["attachments"]),
        projects=project_list(ids),
        root=link["project_id"],
        download=bool(link["download"]),
        attachments=bool(link["attachments"]),
    )


@api.get("/s/<token>/jobs/<int:jid>")
def detail(token, jid):
    link = resolve(token)
    shared_job(link, jid)
    job = job_detail(jid, link["attachments"])
    for key in ("author", "passport", "checklist", "worker"):
        job.pop(key)
    for f in job["files"]:
        for key in ("cloud", "edition_id", "purpose"):
            f.pop(key, None)
    return job


@api.get("/s/<token>/files/<int:fid>")
def file(token, fid):
    link = resolve(token)
    if not link["attachments"]:
        abort(404)
    attachment = existing("files", fid)
    if link["post_id"]:
        if attachment["post_id"] != link["post_id"]:
            abort(404)
    elif attachment["job_id"]:
        shared_job(link, attachment["job_id"])
    else:
        abort(404)
    if not link["download"]:
        if request.args.get("preview") != "1":
            abort(403, "Скачивание отключено")
        mime = attachment["mime"] or ""
        if mime.startswith("image/"):
            return Response(thumbnail(attachment, 1024), mimetype="image/jpeg")
        if not mime.startswith("video/"):
            abort(403, "Скачивание отключено")
    return serve(attachment)
