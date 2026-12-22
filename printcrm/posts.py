"""Notes and manuals store data blocks, never user-supplied HTML or iframe tags."""

import json
import re
import time
from urllib.parse import parse_qs, urlsplit

from flask import Blueprint, abort, g

from .access import check_post
from .db import body, boolean, check_version, existing, field, rows, transaction
from .files import collect, discard
from .records import log, stash

api = Blueprint("posts", __name__, url_prefix="/api")


def video_url(value):
    try:
        url = urlsplit(value if "://" in value else "https://" + value)
        host = url.hostname
        if url.scheme not in ("http", "https") or url.username or url.port:
            abort(400, "Укажите обычную ссылку на ролик")
    except ValueError:
        abort(400, "Проверьте ссылку на видео")
    path = url.path.strip("/")
    parts = path.split("/")
    ident = ""
    if host in (
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "www.youtube-nocookie.com",
        "youtube-nocookie.com",
    ):
        if path == "watch":
            ident = parse_qs(url.query).get("v", [""])[0]
        if len(parts) == 2 and parts[0] in ("live", "shorts", "embed"):
            ident = parts[1]
    elif host == "youtu.be":
        ident = path
    elif host in ("rutube.ru", "www.rutube.ru"):
        match = re.fullmatch(r"(?:video|shorts|play/embed)/([0-9a-fA-F]{32})", path)
        if match:
            return "https://rutube.ru/play/embed/" + match[1]
    if re.fullmatch(r"[\w-]{11}", ident, re.ASCII):
        return "https://www.youtube-nocookie.com/embed/" + ident
    abort(400, "Не удалось распознать ролик. Вставьте ссылку на видео YouTube или RUTUBE.")


def parse_blocks(data, pid):
    blocks = data.get("blocks")
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= 300:
        abort(400, "Добавьте содержимое публикации. Допускается до 300 блоков.")
    result = []
    files = set()
    for block in blocks:
        if not isinstance(block, dict):
            abort(400, "Проверьте содержимое публикации")
        kind = field(block, "type", 16, True)
        item = {"type": kind}
        if kind in ("text", "heading", "quote"):
            item["text"] = field(block, "text", 200 if kind == "heading" else 30000, True)
        elif kind == "video":
            item["url"] = video_url(field(block, "url", 1500, True))
            item["text"] = field(block, "text", 500)
        elif kind == "file":
            file = existing("files", block.get("file_id"))
            if (
                file["uploader"] != g.user["id"]
                or file["job_id"] is not None
                or file["post_id"] not in (None, pid)
            ):
                abort(404, "Файл недоступен для этой публикации")
            item.update(file_id=file["id"], text=field(block, "text", 500))
            files.add(file["id"])
        else:
            abort(400, "Неизвестный тип блока")
        result.append(item)
    return json.dumps(result, ensure_ascii=False), files


@api.get("/posts")
def index():
    return rows(
        """SELECT p.id,p.kind,p.title,p.created,p.updated,p.team,u.name AS author,
        p.owner=? AS mine, s.post_id IS NOT NULL AND p.owner=? AS shared,
        (SELECT COUNT(*) FROM files f WHERE f.post_id=p.id) AS file_count
        FROM posts p JOIN users u ON p.owner=u.id LEFT JOIN shares s ON s.post_id=p.id
        WHERE p.owner=? OR p.team=1 ORDER BY p.updated DESC,p.id DESC""",
        *([g.user["id"]] * 3),
    )


def post_detail(pid, public=False):
    post = dict(existing("posts", pid))
    owner = post.pop("owner")
    post["author"] = existing("users", owner)["name"]
    post["mine"] = not public and g.user["id"] == owner
    post["blocks"] = json.loads(post["blocks"])
    post["files"] = rows("SELECT id,name,size,mime FROM files WHERE post_id=?", pid)
    if public:
        post.pop("team")
        post.pop("version")
    return post


@api.get("/posts/<int:pid>")
def detail(pid):
    check_post(pid)
    return post_detail(pid)


@api.post("/posts/preview")
def preview():
    data = body()
    pid = data.get("id")
    if pid is not None:
        check_post(pid, write=True)
    parsed, _ = parse_blocks(data, pid)
    return {"blocks": json.loads(parsed)}


@api.post("/posts")
@api.put("/posts/<int:pid>")
def save(pid=None):
    data = body()
    kind = field(data, "kind", 10, True)
    if kind not in ("manual", "note"):
        abort(400, "Укажите тип публикации")
    title = field(data, "title", 200, True)
    now = int(time.time())
    with transaction() as conn:
        old = None
        if pid is not None:
            old = check_post(pid, write=True)
            check_version(old, data)
        blocks, files = parse_blocks(data, pid)
        team = boolean(data, "team", bool(old and old["team"]))
        if old:
            conn.execute(
                """UPDATE posts SET title=?,kind=?,blocks=?,team=?,updated=?,version=version+1
                       WHERE id=?""",
                (title, kind, blocks, team, now, pid),
            )
        else:
            pid = conn.execute(
                """INSERT INTO posts(title,kind,blocks,team,updated,created,owner)
                VALUES(?,?,?,?,?,?,?)""",
                (title, kind, blocks, team, now, now, g.user["id"]),
            ).lastrowid
        for f in rows("SELECT id FROM files WHERE post_id=?", pid):
            if f["id"] not in files:
                discard("id", f["id"])
        conn.executemany("UPDATE files SET post_id=? WHERE id=?", [(pid, fid) for fid in files])
        log("posts", pid, "Публикация изменена" if old else "Публикация создана")
    if old:
        collect()
    return {"id": pid}


@api.delete("/posts/<int:pid>")
def delete(pid):
    with transaction():
        check_version(check_post(pid, write=True), body())
        stash("posts", pid)
    collect()
    return {"ok": True}
