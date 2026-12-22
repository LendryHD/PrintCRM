"""Private record tools. A trashed attachment retains its storage key until purge."""

import json
import sqlite3
import time
from io import BytesIO

import segno
from flask import Blueprint, Response, abort, current_app, g, request
from werkzeug.exceptions import HTTPException

from .access import check_file, check_post, check_project, job_project
from .auth import require
from .db import body, db, existing, field, rows, transaction

api = Blueprint("records", __name__, url_prefix="/api")
KINDS = {"projects", "jobs", "sites", "posts", "files", "floors"}


def log(kind, ident, action):
    db().execute(
        "INSERT INTO history VALUES(?,?,?,?,?)", (kind, ident, g.user["id"], int(time.time()), action)
    )


def read(kind, ident):
    if kind not in KINDS:
        abort(404)
    item = dict(existing(kind, ident))
    if kind == "projects":
        check_project(ident)
    if kind == "sites":
        check_project(item["project_id"])
    if kind == "jobs":
        job_project(ident)
    if kind == "posts":
        check_post(ident)
    if kind == "files":
        check_file(item)
    if kind == "floors":
        read("sites", item["site_id"])
    return item


@api.get("/<kind>/<int:ident>/history")
def history(kind, ident):
    read(kind, ident)
    return rows(
        """SELECT h.action,h.created,u.name FROM history h JOIN users u ON h.actor=u.id
        WHERE kind=? AND entity=? ORDER BY h.rowid DESC LIMIT 300""",
        kind,
        ident,
    )


@api.get("/<kind>/<int:ident>/qr")
def qr(kind, ident):
    if kind not in ("jobs", "projects", "posts", "sites"):
        abort(404)
    read(kind, ident)
    base = (
        request.host_url.replace("http://", "https://", 1)
        if current_app.config["SECURE"]
        else request.host_url
    )
    target = base + f"#{kind}-{ident}"
    out = BytesIO()
    segno.make_qr(target).save(out, kind="png", scale=8)
    return Response(out.getvalue(), mimetype="image/png")


@api.get("/favorites")
def favorites():
    result = []
    for f in rows("SELECT kind,entity FROM favorites WHERE user=? ORDER BY rowid DESC", g.user["id"]):
        try:
            item = read(f["kind"], f["entity"])
        except HTTPException:
            continue
        result.append(dict(f, name=item.get("name") or item.get("title")))
    return result


@api.route("/<kind>/<int:ident>/favorite", methods=["PUT", "DELETE"])
def favorite(kind, ident):
    if kind not in ("jobs", "projects", "posts", "sites"):
        abort(404)
    with transaction() as conn:
        read(kind, ident)
        conn.execute(
            "INSERT OR IGNORE INTO favorites VALUES(?,?,?)"
            if request.method == "PUT"
            else "DELETE FROM favorites WHERE user=? AND kind=? AND entity=?",
            (g.user["id"], kind, ident),
        )
    return {"ok": True}


def stash(kind, ident):
    item = read(kind, ident)
    saved = {kind: [item]}
    if kind == "jobs":
        for table in ("editions", "pins", "comments", "files"):
            saved[table] = rows(f"SELECT * FROM {table} WHERE job_id=?", ident)
    if kind == "jobs" and saved["pins"]:
        pin = saved["pins"][0]
        if pin["wall"] is not None:
            pin["wall_shape"] = json.loads(existing("floors", pin["floor_id"])["plan"])[pin["wall"]]
    if kind == "posts":
        saved["files"] = rows("SELECT * FROM files WHERE post_id=?", ident)
    if kind == "sites":
        for table in ("floors", "visits"):
            saved[table] = rows(f"SELECT * FROM {table} WHERE site_id=?", ident)
    if kind == "floors":
        saved["pins"] = rows("SELECT * FROM pins WHERE floor_id=?", ident)
    if kind in ("jobs", "posts"):
        db().executemany("DELETE FROM files WHERE id=?", [(f["id"],) for f in saved["files"]])
    db().execute(
        "INSERT INTO trash(kind,name,deleted,actor,content) VALUES(?,?,?,?,?)",
        (
            kind,
            item.get("name") or item.get("title"),
            int(time.time()),
            g.user["id"],
            json.dumps(saved, ensure_ascii=False),
        ),
    )
    db().execute(f"DELETE FROM {kind} WHERE id=?", (ident,))
    log(kind, ident, "Перенесено в корзину")


@api.get("/trash")
def trash():
    return rows("SELECT id,kind,name,deleted FROM trash WHERE actor=? ORDER BY id DESC", g.user["id"])


@api.route("/trash/<int:tid>", methods=["POST", "DELETE"])
def recover(tid):
    with transaction() as conn:
        t = existing("trash", tid)
        if t["actor"] != g.user["id"]:
            abort(404)
        kind = t["kind"]
        saved = json.loads(t["content"])
        item = saved[kind][0]
        if request.method == "POST" and kind == "projects":
            check_project(item["parent_id"], owner=True)
        if kind in ("jobs", "sites", "files", "floors"):
            require("delete" if kind != "floors" else "edit")
        if request.method == "POST":
            if kind == "files":
                job_project(item["job_id"], write=True)
            elif kind in ("jobs", "sites", "floors"):
                site = item if kind == "sites" else existing("sites", item["site_id"])
                check_project(site["project_id"], write=True)
        if request.method == "DELETE":
            for f in saved.get("files", []):
                conn.execute("INSERT OR IGNORE INTO garbage VALUES(?,?)", (f["object_key"], f["store_id"]))
            conn.execute("DELETE FROM favorites WHERE kind=? AND entity=?", (kind, item["id"]))
        else:
            if "version" in item:
                item["version"] += 1
            try:
                for table, records in saved.items():
                    for row in records:
                        if table == "pins":
                            match = conn.execute(
                                """SELECT 1 FROM jobs j JOIN floors f ON j.site_id=f.site_id
                                WHERE j.id=? AND f.id=? AND NOT EXISTS(SELECT 1 FROM pins WHERE job_id=j.id)""",
                                (row["job_id"], row["floor_id"]),
                            ).fetchone()
                            if not match:
                                continue
                            if kind == "jobs" and row["wall"] is not None:
                                shape = row.pop("wall_shape", None)
                                floor = json.loads(existing("floors", row["floor_id"])["plan"])
                                row["wall"] = floor.index(shape) if shape in floor else None
                        conn.execute(
                            f"INSERT INTO {table} ({','.join(row)}) VALUES({','.join('?' for _ in row)})",
                            list(row.values()),
                        )
            except sqlite3.IntegrityError:
                abort(409, "Сначала восстановите родительскую запись или освободите номер этажа")
            log(kind, item["id"], "Восстановлено")
        conn.execute("DELETE FROM trash WHERE id=?", (tid,))
    if request.method == "DELETE":
        from .files import collect

        collect()
    return {"ok": True}


@api.post("/jobs/<int:jid>/comments")
def comment(jid):
    require("edit")
    with transaction() as conn:
        job_project(jid, write=True)
        conn.execute(
            "INSERT INTO comments(job_id,author,created,content) VALUES(?,?,?,?)",
            (jid, g.user["id"], int(time.time()), field(body(), "text", 4000, True)),
        )
        log("jobs", jid, "Добавлен комментарий")
    return {"ok": True}
