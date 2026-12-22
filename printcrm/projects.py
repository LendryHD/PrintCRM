"""A project tree belongs to one owner. Invitations inherit down the tree."""

import time

from flask import Blueprint, abort, g

from .access import check_project, descendants, project_list, project_roles
from .db import body, boolean, check_version, existing, field, one, rows, transaction
from .records import log, stash

api = Blueprint("projects", __name__, url_prefix="/api")


@api.get("/projects")
def projects():
    roles = project_roles()
    projects = project_list(roles)
    links = {
        r["project_id"]: r
        for r in rows(
            """SELECT s.project_id,s.subtree,s.attachments
        FROM shares s JOIN projects p ON p.id=s.project_id WHERE p.owner=?""",
            g.user["id"],
        )
    }
    for p in projects:
        p["role"] = roles[p["id"]]
        p["link"] = links.get(p["id"])
    invites = rows(
        """SELECT p.id,p.name,m.role,u.name AS author FROM projects p
        JOIN users u ON u.id=p.owner JOIN members m ON m.project_id=p.id
        WHERE m.user_id=? AND m.accepted=0 ORDER BY p.name""",
        g.user["id"],
    )
    return {"projects": projects, "invites": invites}


@api.post("/projects")
@api.put("/projects/<int:pid>")
def save_project(pid=None):
    data = body()
    now = int(time.time())
    name = field(data, "name", 160, True)
    note = field(data, "description", 4000)
    with transaction() as conn:
        old = None
        if pid is not None:
            check_project(pid, owner=True)
            old = existing("projects", pid)
            check_version(old, data)
        parent = data.get("parent_id", old["parent_id"] if old else None)
        check_project(parent, owner=True)
        if old:
            if parent != old["parent_id"] and parent in descendants(pid):
                abort(400, "Проект нельзя поместить внутрь собственной ветки")
            conn.execute(
                """UPDATE projects SET name=?,description=?,parent_id=?,updated=?,
                              version=version+1 WHERE id=?""",
                (name, note, parent, now, pid),
            )
        else:
            pid = conn.execute(
                """INSERT INTO projects(name,description,parent_id,owner,created,updated)
                  VALUES(?,?,?,?,?,?)""",
                (name, note, parent, g.user["id"], now, now),
            ).lastrowid
        log("projects", pid, "Изменены данные проекта" if old else "Проект создан")
    return {"id": pid}


@api.delete("/projects/<int:pid>")
def delete_project(pid):
    with transaction():
        check_project(pid, owner=True)
        check_version(existing("projects", pid), body())
        if one("SELECT 1 FROM projects WHERE parent_id=?", pid) or one(
            "SELECT 1 FROM sites WHERE project_id=?", pid
        ):
            abort(409, "Сначала перенесите или удалите вложенные проекты и объекты")
        stash("projects", pid)
    return {"ok": True}


@api.get("/projects/<int:pid>/members")
def list_members(pid):
    check_project(pid, owner=True)
    return rows(
        """WITH RECURSIVE parents(id,parent_id,name) AS (
        SELECT id,parent_id,name FROM projects WHERE id=?
        UNION SELECT p.id,p.parent_id,p.name FROM projects p JOIN parents a ON p.id=a.parent_id
        ) SELECT m.project_id,m.role,m.accepted,u.id,u.name,u.login,p.name AS source
          FROM members m JOIN parents p ON m.project_id=p.id JOIN users u ON u.id=m.user_id
          WHERE p.id=? OR m.accepted=1 ORDER BY u.name""",
        pid,
        pid,
    )


@api.post("/projects/<int:pid>/members")
def invite(pid):
    data = body()
    login = field(data, "login", 64, True).casefold()
    role = field(data, "role", 10, True)
    if role not in ("viewer", "editor"):
        abort(400, "Выберите доступ к проекту")
    with transaction() as conn:
        check_project(pid, owner=True)
        user = one("SELECT id FROM users WHERE login=? AND active=1", login)
        if not user:
            abort(404, "Активный пользователь с таким логином не найден")
        if user["id"] == g.user["id"]:
            abort(400, "Вы уже владелец проекта")
        conn.execute(
            """INSERT INTO members(project_id,user_id,role) VALUES(?,?,?)
            ON CONFLICT(project_id,user_id) DO UPDATE SET role=excluded.role""",
            (pid, user["id"], role),
        )
    return {"ok": True}


@api.delete("/projects/<int:pid>/members/<int:uid>")
def remove_member(pid, uid):
    with transaction() as conn:
        check_project(pid, owner=True)
        conn.execute("DELETE FROM members WHERE project_id=? AND user_id=?", (pid, uid))
    return {"ok": True}


@api.post("/invitations/<int:pid>")
def respond(pid):
    accept = boolean(body(), "accept")
    with transaction() as conn:
        if not one(
            "SELECT 1 FROM members WHERE project_id=? AND user_id=? AND accepted=0", pid, g.user["id"]
        ):
            abort(404, "Приглашение больше не действует")
        sql = "UPDATE members SET accepted=1" if accept else "DELETE FROM members"
        conn.execute(sql + " WHERE project_id=? AND user_id=?", (pid, g.user["id"]))
    return {"ok": True}
