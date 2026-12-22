"""Sites, wall prints, and a constrained vector format for room plans."""

import json
import math
import time
from datetime import date

from flask import Blueprint, abort, g

from .access import check_project, check_transfer, job_project, project_roles
from .auth import require
from .db import body, boolean, check_version, db, existing, field, rows, transaction
from .files import attachments
from .records import log, stash

api = Blueprint("work", __name__, url_prefix="/api")


def validate_plan(plan):
    if not isinstance(plan, list) or len(plan) > 400:
        abort(400, "На схеме допускается до 400 элементов")
    result = []
    symbols = {"door", "window", "opening", "stairs", "column", "arrow"}
    counts = {
        "room": 2,
        "wall": 2,
        "pin": 1,
        "label": 1,
        "pen": None,
        **dict.fromkeys(symbols, 2),
    }
    pins = total = 0
    for shape in plan:
        if not isinstance(shape, dict):
            abort(400, "Некорректная схема")
        kind = field(shape, "kind", 10)
        points = shape.get("p")
        if kind not in counts or not isinstance(points, list) or not points:
            abort(400, "Неизвестный элемент схемы")
        if counts[kind] and len(points) != counts[kind]:
            abort(400, "Некорректная фигура")
        pins += kind == "pin"
        total += len(points)
        if pins > 1 or total > 16000:
            abort(400, "Слишком сложная схема либо несколько меток")
        for pt in points:
            if (
                not isinstance(pt, list)
                or len(pt) != 2
                or not all(type(n) is int and 0 <= n <= bound for n, bound in zip(pt, (800, 480)))
            ):
                abort(400, "Некорректные координаты")
        item = {"kind": kind, "p": points}
        if kind in symbols:
            (x, y), (a, b) = points
            if (x == a and y == b) or (kind == "column" and (x == a or y == b)):
                abort(400, "Укажите размер элемента схемы")
        if kind == "door" and boolean(shape, "flip"):
            item["flip"] = True
        if kind == "label":
            item["text"] = field(shape, "text", 60, True)
        if kind == "wall":
            for key in ("length", "height"):
                v = shape.get(key)
                if v is not None:
                    if type(v) is not int or not 1 <= v <= 1000000:
                        abort(400, "Проверьте размер стены в мм")
                    item[key] = v
        result.append(item)
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))


def day(data, key):
    value = field(data, key, 10)
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        abort(400, "Проверьте дату")


@api.get("/board")
def board():
    return scoped_board(project_roles(), common=True)


def scoped_board(ids, common=False, files=True):
    marks = ",".join("?" for _ in ids) or "NULL"
    scope = f"s.project_id IN ({marks})"
    if common:
        scope += " OR s.project_id IS NULL"
    sites = rows(f"SELECT s.* FROM sites s WHERE {scope} ORDER BY s.name", *ids)
    media = (
        """(SELECT count(*) FROM files WHERE job_id=j.id) AS file_count,
           (SELECT min(id) FROM files WHERE job_id=j.id AND mime LIKE 'image/%') AS preview"""
        if files
        else "0 AS file_count,NULL AS preview"
    )
    staff = (
        """COALESCE(NULLIF(json_extract(j.passport,'$.operator'),''),(SELECT name FROM users WHERE id=COALESCE(j.worker,j.author)), '') AS staff,
        json_extract(j.passport,'$.minutes') AS minutes,"""
        if common
        else ""
    )
    jobs = rows(
        f"""SELECT j.id, j.title, j.description, j.location, j.site_id, j.planned, j.printed,
              j.width_mm, j.height_mm, j.area, j.manual, j.version, j.plan!='[]' AS has_plan,
              j.stage,{staff}{media} FROM jobs j JOIN sites s ON j.site_id=s.id WHERE {scope}
              ORDER BY j.printed IS NOT NULL, CASE WHEN j.printed IS NULL THEN j.planned END,
              j.printed DESC, j.id DESC""",
        *ids,
    )
    return {"sites": sites, "jobs": jobs}


def site_fields(data):
    if not isinstance(data, dict):
        abort(400, "Укажите объект")
    return (field(data, "name", 160, True), field(data, "address", 350), field(data, "description", 4000))


def insert_site(data):
    values = site_fields(data)
    pid = data.get("project_id")
    check_project(pid, write=True)
    return (
        db()
        .execute("INSERT INTO sites(name,address,description,project_id) VALUES(?,?,?,?)", (*values, pid))
        .lastrowid
    )


@api.post("/sites")
@api.put("/sites/<int:sid>")
def save_site(sid=None):
    require("edit")
    data = body()
    with transaction() as conn:
        if sid is not None:
            site = existing("sites", sid)
            check_project(site["project_id"], write=True)
            check_version(site, data)
            pid = data.get("project_id", site["project_id"])
            check_transfer(site["project_id"], pid)
            conn.execute(
                "UPDATE sites SET name=?,address=?,description=?,project_id=?,version=version+1 WHERE id=?",
                (*site_fields(data), pid, sid),
            )
        else:
            sid = insert_site(data)
        log("sites", sid, "Обновлены данные объекта" if "version" in data else "Объект создан")
    return {"id": sid}


@api.delete("/sites/<int:sid>")
def remove_site(sid):
    require("delete")
    with transaction() as conn:
        site = existing("sites", sid)
        check_project(site["project_id"], write=True)
        check_version(site, body())
        if conn.execute("SELECT id FROM jobs WHERE site_id=?", (sid,)).fetchone():
            abort(409, "Сначала перенесите или удалите рисунки объекта")
        stash("sites", sid)
    return {"ok": True}


@api.get("/jobs/<int:jid>")
def detail(jid):
    job_project(jid)
    job = job_detail(jid)
    job["comments"] = rows(
        "SELECT c.content,c.created,u.name FROM comments c JOIN users u ON u.id=c.author WHERE job_id=? ORDER BY c.id",
        jid,
    )
    job["editions"] = rows(
        "SELECT e.*,u.name FROM editions e JOIN users u ON u.id=e.author WHERE job_id=? ORDER BY number DESC",
        jid,
    )
    for k in ("passport", "checklist"):
        job[k] = json.loads(job[k])
    return job


def job_detail(jid, files=True):
    job = dict(existing("jobs", jid))
    job["plan"] = json.loads(job["plan"])
    job["files"] = attachments(jid) if files else []
    return job


@api.post("/jobs")
@api.put("/jobs/<int:jid>")
def save_job(jid=None):
    require("edit")
    data = body()
    planned, printed = day(data, "planned"), day(data, "printed")
    if not (planned or printed):
        abort(400, "Укажите дату в плане или дату печати")
    w, h = data.get("width_mm"), data.get("height_mm")
    if not all(type(n) is int and 0 < n <= 1_000_000 for n in (w, h)):
        abort(400, "Размеры должны быть от 1 мм до 1000 м, с точностью до миллиметра")
    manual = boolean(data, "manual")
    area = data.get("area") if manual else w * h / 1_000_000
    if type(area) not in (int, float) or not 0.000001 <= area <= 1_000_000 or not math.isfinite(area):
        abort(400, "Укажите положительную площадь до 1 000 000 м²")
    values = (
        field(data, "title", 160, True),
        field(data, "description", 8000),
        field(data, "location", 350),
        planned,
        printed,
        w,
        h,
        round(area, 6),
        manual,
        validate_plan(data.get("plan", [])),
        int(time.time()),
    )
    with transaction() as conn:
        prior = existing("jobs", jid) if jid is not None else None
        if jid is not None:
            old = job_project(jid, write=True)
            check_version(existing("jobs", jid), data)
        if "new_site" in data:
            sid = insert_site(data["new_site"])
        else:
            sid = existing("sites", data.get("site_id"))["id"]
        pid = existing("sites", sid)["project_id"]
        check_project(pid, write=True)
        if jid is not None:
            check_transfer(old, pid)
            conn.execute(
                """UPDATE jobs SET title=?,description=?,location=?,planned=?,printed=?,
                         width_mm=?,height_mm=?,area=?,manual=?,plan=?,updated=?,site_id=?,
                         version=version+1 WHERE id=?""",
                (*values, sid, jid),
            )
        else:
            jid = conn.execute(
                """INSERT INTO jobs(title,description,location,planned,printed,width_mm,
                               height_mm,area,manual,plan,updated,site_id,author)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (*values, sid, g.user["id"]),
            ).lastrowid
        previous = prior["stage"] if prior else "planned"
        stage = "printed" if printed else data.get("stage", previous)
        if not printed and stage == "printed":
            stage = "planned"
        if stage not in ("planned", "printed", "approval", "progress", "reprint"):
            abort(400, "Проверьте статус")
        passport = data.get("passport", json.loads(prior["passport"]) if prior else {})
        if not isinstance(passport, dict):
            abort(400)
        passport = {
            key: field(passport, key, 200)
            for key in (
                "printer",
                "dpi",
                "passes",
                "profile",
                "mode",
                "white",
                "uv",
                "surface",
                "color",
                "height",
                "minutes",
                "operator",
            )
        }
        for key in ("height", "minutes", "passes"):
            val = passport[key]
            if val and (not val.isdecimal() or int(val) > 1000000):
                abort(400, "Проверьте высоту, время и PASS")
        checklist = data.get("checklist", json.loads(prior["checklist"]) if prior else [])
        if (
            not isinstance(checklist, list)
            or len(checklist) > 20
            or any(type(v) is not bool for v in checklist)
        ):
            abort(400)
        worker = g.user["id"] if printed and previous != "printed" else (prior["worker"] if prior else None)
        conn.execute(
            "UPDATE jobs SET stage=?,passport=?,checklist=?,worker=? WHERE id=?",
            (stage, json.dumps(passport, ensure_ascii=False), json.dumps(checklist), worker, jid),
        )
        if prior and prior["site_id"] != sid:
            conn.execute("DELETE FROM pins WHERE job_id=?", (jid,))
        if prior:
            updated = existing("jobs", jid)
            labels = {
                "title": "название",
                "description": "описание",
                "location": "место",
                "planned": "план",
                "printed": "дата печати",
                "width_mm": "ширина",
                "height_mm": "высота",
                "area": "площадь",
                "plan": "схема",
                "site_id": "объект",
                "stage": "статус",
                "passport": "паспорт",
                "checklist": "подготовка",
            }
            changes = ", ".join(v for k, v in labels.items() if prior[k] != updated[k])
            log("jobs", jid, "Изменено: " + changes if changes else "Сохранено")
        else:
            log("jobs", jid, "Рисунок создан")
    return {"id": jid}


@api.delete("/jobs/<int:jid>")
def remove_job(jid):
    require("delete")
    with transaction():
        job_project(jid, write=True)
        check_version(existing("jobs", jid), body())
        stash("jobs", jid)
    return {"ok": True}
