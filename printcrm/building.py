"""A site's floors and independent, movable print markers."""

import base64
import json
import sqlite3
import tempfile

from flask import Blueprint, Response, abort, request

from .access import check_project, job_project
from .assets import render
from .auth import require
from .db import body, check_version, existing, field, rows, transaction
from .records import log, stash
from .work import validate_plan

api = Blueprint("building", __name__, url_prefix="/api")


def site(sid, write=False):
    if write:
        require("edit")
    check_project(existing("sites", sid)["project_id"], write=write)


def floor_list(sid):
    result = rows(
        "SELECT id,name,level,version,plan,background!='' AS image FROM floors WHERE site_id=? ORDER BY level",
        sid,
    )
    for floor in result:
        floor["plan"] = json.loads(floor["plan"])
        floor["pins"] = rows("SELECT job_id,x,y,wall FROM pins WHERE floor_id=?", floor["id"])
    return result


@api.get("/sites/<int:sid>/floors")
def floors(sid):
    site(sid)
    return floor_list(sid)


@api.post("/sites/<int:sid>/floors")
@api.put("/sites/<int:sid>/floors/<int:fid>")
def save(sid, fid=None):
    data = body()
    name = field(data, "name", 120, True)
    level = data.get("level")
    if type(level) is not int or not -100 <= level <= 999:
        abort(400, "Проверьте номер этажа")
    plan = validate_plan(data.get("plan", []))
    if any(s["kind"] == "pin" for s in json.loads(plan)):
        abort(400, "Размещайте рисунки на готовом плане")
    with transaction() as conn:
        site(sid, True)
        try:
            if fid is None:
                fid = conn.execute(
                    "INSERT INTO floors(name,level,plan,site_id) VALUES(?,?,?,?)", (name, level, plan, sid)
                ).lastrowid
            else:
                floor = existing("floors", fid)
                if floor["site_id"] != sid:
                    abort(404)
                check_version(floor, data)
                conn.execute(
                    "UPDATE floors SET name=?,level=?,plan=?,version=version+1 WHERE id=?",
                    (name, level, plan, fid),
                )
                # Keep wall links when unrelated items were added or removed.
                shapes = json.loads(plan)
                for pin in rows("SELECT job_id,wall FROM pins WHERE floor_id=? AND wall IS NOT NULL", fid):
                    old = json.loads(floor["plan"])[pin["wall"]]
                    index = next(
                        (i for i, s in enumerate(shapes) if s["kind"] == "wall" and s["p"] == old["p"]), None
                    )
                    conn.execute("UPDATE pins SET wall=? WHERE job_id=?", (index, pin["job_id"]))
        except sqlite3.IntegrityError:
            abort(409, "Этаж с таким номером уже существует")
        log("sites", sid, "Сохранён план · " + name)
    return {"id": fid, "version": existing("floors", fid)["version"]}


@api.route("/floors/<int:fid>/image", methods=["GET", "PUT", "DELETE"])
def image(fid):
    floor = existing("floors", fid)
    site(floor["site_id"], request.method not in ("GET", "HEAD"))
    if request.method in ("GET", "HEAD"):
        if not floor["background"]:
            abort(404)
        return Response(base64.b64decode(floor["background"]), mimetype="image/jpeg")
    background = ""
    if request.method == "PUT":
        require("upload")
        page = request.args.get("page", 1, type=int)
        if not 1 <= page <= 10000:
            abort(400)
        request.max_content_length = 64 * 1024**2
        with tempfile.NamedTemporaryFile() as temp:
            while chunk := request.stream.read(1024**2):
                temp.write(chunk)
            temp.flush()
            background = base64.b64encode(render(temp.name, page, 2200)).decode()
    with transaction() as conn:
        site(floor["site_id"], True)
        check_version(existing("floors", fid), {"version": request.args.get("version", type=int)})
        conn.execute("UPDATE floors SET background=?,version=version+1 WHERE id=?", (background, fid))
        log("sites", floor["site_id"], "Изменена подложка · " + floor["name"])
    return {"ok": True}


@api.delete("/floors/<int:fid>")
def remove(fid):
    with transaction():
        floor = existing("floors", fid)
        site(floor["site_id"], True)
        check_version(floor, body())
        stash("floors", fid)
        log("sites", floor["site_id"], "Удалён этаж · " + floor["name"])
    return {"ok": True}


@api.route("/jobs/<int:jid>/pin", methods=["PUT", "DELETE"])
def place(jid):
    require("edit")
    with transaction() as conn:
        job_project(jid, write=True)
        if request.method == "DELETE":
            conn.execute("DELETE FROM pins WHERE job_id=?", (jid,))
            log("jobs", jid, "Метка удалена")
        else:
            data = body()
            floor = existing("floors", data.get("floor_id"))
            if floor["site_id"] != existing("jobs", jid)["site_id"]:
                abort(404)
            check_version(floor, data)
            x, y, wall = data.get("x"), data.get("y"), data.get("wall")
            if type(x) is not int or type(y) is not int or not (0 <= x <= 800 and 0 <= y <= 480):
                abort(400)
            if wall is not None:
                shapes = json.loads(floor["plan"])
                if type(wall) is not int or not 0 <= wall < len(shapes) or shapes[wall]["kind"] != "wall":
                    abort(400)
                (a, b), (c, d) = shapes[wall]["p"]
                t = max(
                    0, min(1, ((x - a) * (c - a) + (y - b) * (d - b)) / max(1, (c - a) ** 2 + (d - b) ** 2))
                )
                x, y = round(a + (c - a) * t), round(b + (d - b) * t)
            conn.execute("INSERT OR REPLACE INTO pins VALUES(?,?,?,?,?)", (jid, floor["id"], x, y, wall))
            log("jobs", jid, "Метка · " + floor["name"])
    return {"ok": True}
