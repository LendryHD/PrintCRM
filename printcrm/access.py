"""Shared authorization for the journal, attachments, exports and collaboration."""

from flask import abort, g

from .db import existing, rows


def project_roles():
    # A direct invitation never narrows an inherited grant. Pending invites grant nothing.
    result = rows(
        """
        WITH RECURSIVE grants(id,level) AS (
          SELECT id,3 FROM projects WHERE owner=?
          UNION
          SELECT project_id,CASE role WHEN 'editor' THEN 2 ELSE 1 END
          FROM members WHERE user_id=? AND accepted=1
          UNION
          SELECT p.id,a.level FROM projects p JOIN grants a ON p.parent_id=a.id
        ) SELECT id,MAX(level) AS level FROM grants GROUP BY id
    """,
        g.user["id"],
        g.user["id"],
    )
    return {r["id"]: ("", "viewer", "editor", "owner")[r["level"]] for r in result}


def check_project(pid, write=False, owner=False):
    # NULL is the original team-wide journal. It cannot itself be shared by link.
    if pid is None:
        return
    if type(pid) is not int or pid <= 0 or pid >= 2**63:
        abort(400, "Проверьте выбранный проект")
    role = project_roles().get(pid)
    if not role:
        abort(404, "Проект недоступен")
    if (write and role == "viewer") or (owner and role != "owner"):
        abort(403, "Недостаточно прав в проекте")


def check_transfer(old, new):
    if old != new:
        from .auth import require

        require("delete")
        check_project(old, owner=True)
        check_project(new, owner=True)


def job_project(jid, write=False):
    job = existing("jobs", jid)
    project = existing("sites", job["site_id"])["project_id"]
    check_project(project, write)
    return project


def check_post(pid, write=False):
    post = existing("posts", pid)
    if post["owner"] != g.user["id"] and (write or not post["team"]):
        abort(404, "Публикация недоступна")
    return post


def check_file(file, write=False):
    if file["job_id"]:
        job_project(file["job_id"], write)
    elif file["post_id"]:
        check_post(file["post_id"], write)
    elif file["uploader"] != g.user["id"]:
        abort(404)


def descendants(pid):
    return {
        r["id"]
        for r in rows(
            """WITH RECURSIVE branch(id) AS (
             SELECT id FROM projects WHERE id=?
             UNION SELECT p.id FROM projects p JOIN branch b ON p.parent_id=b.id
             ) SELECT id FROM branch""",
            pid,
        )
    }


def project_list(ids):
    if not ids:
        return []
    projects = rows(
        f"""SELECT p.id,p.parent_id,p.name,p.description,p.created,p.updated,p.version,
        u.name AS author FROM projects p JOIN users u ON u.id=p.owner
        WHERE p.id IN ({",".join("?" for _ in ids)}) ORDER BY p.name,p.id""",
        *ids,
    )
    for project in projects:
        if project["parent_id"] not in ids:
            project["parent_id"] = None
    return projects
