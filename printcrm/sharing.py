"""Read-only, revocable links isolated from the visitor's account and cookies."""

import re
import secrets

from flask import Blueprint, abort, current_app, request
from werkzeug.exceptions import NotFound

from .access import check_post, check_project, descendants, project_list
from .auth import digest
from .db import body, boolean, cipher, existing, one, transaction
from .files import serve
from .posts import post_detail
from .work import job_detail, scoped_board

api = Blueprint("sharing", __name__)


def describe(link):
    if not link:
        return {"enabled": False}
    return {
        "enabled": True,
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
        return describe(current())


def resolve(token):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", token):
        abort(404, "Ссылка недействительна")
    link = one("SELECT * FROM shares WHERE digest=?", digest(token))
    if not link:
        abort(404, "Доступ по ссылке закрыт")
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


@api.get("/s/<token>")
def landing(token):
    try:
        resolve(token)
    except NotFound:
        return (
            """<!doctype html><html lang="ru"><meta charset="utf-8">
              <meta name="viewport" content="width=device-width, initial-scale=1">
              <title>Доступ закрыт · PrintCRM</title><link rel="stylesheet" href="/static/style.css">
              <main class="loading"><section class="panel pad"><h1>Ссылка недоступна</h1>
              <p>Проверьте адрес или попросите владельца отправить новую ссылку.</p></section></main></html>""",
            404,
        )
    return current_app.send_static_file("index.html")


@api.get("/s/<token>/data")
def content(token):
    link = resolve(token)
    if link["post_id"]:
        return {"post": post_detail(link["post_id"], public=True)}
    ids = branch(link)
    return dict(
        scoped_board(ids, files=link["attachments"]),
        projects=project_list(ids),
        root=link["project_id"],
        attachments=bool(link["attachments"]),
    )


@api.get("/s/<token>/jobs/<int:jid>")
def detail(token, jid):
    link = resolve(token)
    shared_job(link, jid)
    job = job_detail(jid, link["attachments"])
    job.pop("author")
    for f in job["files"]:
        f.pop("cloud", None)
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
    return serve(attachment)
