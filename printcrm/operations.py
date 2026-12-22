"""Team inventory and project-scoped site visits."""

import re
import sqlite3
import time

from flask import Blueprint, abort, g

from .access import check_project, project_roles
from .auth import require
from .db import body, existing, field, rows, transaction
from .records import log
from .work import day

api = Blueprint("operations", __name__, url_prefix="/api")


@api.get("/visits")
def visits():
    roles = project_roles()
    return rows(
        f"""SELECT v.*,u.name FROM visits v JOIN sites s ON s.id=v.site_id JOIN users u ON v.author=u.id
        WHERE s.project_id IS NULL OR s.project_id IN ({",".join("?" for _ in roles) or "NULL"})
        ORDER BY v.day,v.at""",
        *roles,
    )


@api.post("/visits")
def schedule():
    require("edit")
    data = body()
    when = day(data, "day")
    at = field(data, "at", 5)
    if not when or (at and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", at)):
        abort(400)
    with transaction() as conn:
        site = existing("sites", data.get("site_id"))
        check_project(site["project_id"], write=True)
        conn.execute(
            "INSERT INTO visits(site_id,author,day,at,note) VALUES(?,?,?,?,?)",
            (site["id"], g.user["id"], when, at, field(data, "note", 500, True)),
        )
        log("sites", site["id"], "Назначен выезд " + when + " " + at)
    return {"ok": True}


@api.delete("/visits/<int:vid>")
def cancel(vid):
    require("edit")
    with transaction() as conn:
        visit = existing("visits", vid)
        check_project(existing("sites", visit["site_id"])["project_id"], write=True)
        if visit["author"] != g.user["id"]:
            require("delete")
        conn.execute("DELETE FROM visits WHERE id=?", (vid,))
        log("sites", visit["site_id"], "Отменён выезд " + visit["day"])
    return {"ok": True}


def amount(data, key):
    n = data.get(key)
    if type(n) not in (int, float) or not -1e9 <= n <= 1e9:
        abort(400, "Проверьте количество")
    return round(n, 3)


@api.get("/stock")
def stock():
    return {
        "items": rows("SELECT * FROM materials ORDER BY id"),
        "events": rows(
            """SELECT m.*,u.name FROM movements m JOIN users u ON m.actor=u.id ORDER BY m.id DESC LIMIT 200"""
        ),
    }


@api.post("/stock")
@api.put("/stock/<int:mid>")
def material(mid=None):
    require("edit")
    data = body()
    minimum = amount(data, "minimum")
    if minimum < 0:
        abort(400)
    name = field(data, "name", 120, True)
    with transaction() as conn:
        try:
            if mid is None:
                mid = conn.execute(
                    "INSERT INTO materials(name,unit,minimum) VALUES(?,?,?)",
                    (name, field(data, "unit", 25, True), minimum),
                ).lastrowid
            else:
                existing("materials", mid)
                conn.execute("UPDATE materials SET name=?,minimum=? WHERE id=?", (name, minimum, mid))
        except sqlite3.IntegrityError:
            abort(409, "Материал с таким названием уже есть")
    return {"id": mid}


@api.post("/stock/<int:mid>/move")
def move(mid):
    require("edit")
    data = body()
    quantity = amount(data, "quantity")
    if not quantity:
        abort(400, "Укажите ненулевое количество")
    with transaction() as conn:
        balance = round(existing("materials", mid)["balance"] + quantity, 3)
        if balance < 0:
            abort(409, "На складе недостаточно материала")
        conn.execute("UPDATE materials SET balance=? WHERE id=?", (balance, mid))
        conn.execute(
            "INSERT INTO movements(material,actor,created,quantity,note,remaining) VALUES(?,?,?,?,?,?)",
            (mid, g.user["id"], int(time.time()), quantity, field(data, "note", 350), balance),
        )
    return {"balance": balance}
