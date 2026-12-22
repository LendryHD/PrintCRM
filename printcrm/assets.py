"""Authenticated previews, versioned originals and streaming archives."""

import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from flask import Blueprint, Response, abort, g, stream_with_context

from .access import check_file, check_project, descendants, job_project
from .auth import require
from .db import body, boolean, existing, field, one, rows, transaction
from .files import connection, download_chunks, path, remote_errors
from .records import log

api = Blueprint("assets", __name__, url_prefix="/api")


def chunks(file):
    key = file["object_key"]
    if file["store_id"]:
        store = existing("stores", file["store_id"])
        with remote_errors():
            yield from download_chunks(connection(store).get_object(store["bucket"], key))
    else:
        with path(key).open("rb") as stream:
            while block := stream.read(256 * 1024):
                yield block


def render(source, page=1, limit=1400):
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                str(Path(__file__).with_name("render_image.py")),
                str(source),
                str(page),
                str(limit),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=22,
            check=True,
        )
    except (subprocess.SubprocessError, OSError):
        abort(422, "Не удалось открыть изображение или страницу PDF. Проверьте формат и размер.")
    return proc.stdout


def thumbnail(file, limit=1400):
    if not file["store_id"]:
        return render(path(file["object_key"]), limit=limit)
    with tempfile.NamedTemporaryFile() as temp:
        for chunk in chunks(file):
            temp.write(chunk)
        temp.flush()
        return render(temp.name, limit=limit)


@api.get("/files/<int:fid>/thumbnail")
def preview(fid):
    file = existing("files", fid)
    check_file(file)
    return Response(thumbnail(file), mimetype="image/jpeg")


@api.post("/jobs/<int:jid>/editions")
@api.put("/jobs/<int:jid>/editions/<int:eid>")
def edition(jid, eid=None):
    require("edit")
    data = body()
    note = field(data, "note", 2000)
    with transaction() as conn:
        job_project(jid, write=True)
        if eid is None:
            number = one("SELECT COALESCE(max(number),0)+1 FROM editions WHERE job_id=?", jid)[0]
            eid = conn.execute(
                "INSERT INTO editions(job_id,number,note,created,author) VALUES(?,?,?,?,?)",
                (jid, number, note, int(time.time()), g.user["id"]),
            ).lastrowid
            action = "Создана версия"
        else:
            current = existing("editions", eid)
            if current["job_id"] != jid:
                abort(404)
            number = current["number"]
            approved = boolean(data, "approved", bool(current["approved"]))
            if approved:
                conn.execute("UPDATE editions SET approved=0 WHERE job_id=?", (jid,))
            conn.execute("UPDATE editions SET note=?,approved=? WHERE id=?", (note, approved, eid))
            action = "Утверждена версия" if approved else "Изменена версия"
        log("jobs", jid, f"{action} ${number}")
    return {"id": eid}


class ZipSink:
    def __init__(self):
        self.pending = []

    def write(self, block):
        if block:
            self.pending.append(block)
        return len(block)

    def flush(self):
        pass

    def take(self):
        blocks, self.pending = self.pending, []
        return blocks


def safe_name(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:110]


def archive_stream(items):
    sink = ZipSink()
    with zipfile.ZipFile(sink, "w", allowZip64=True) as archive:
        for f in items:
            folder = f"{f['project_id']}-{safe_name(f['project'])}/{f['site_id']}-{safe_name(f['site'])}/{f['job_id']}-{safe_name(f['title'])}/"
            if f["number"]:
                folder += f"v{f['number']}/"
            with archive.open(
                folder + str(f["id"]) + "-" + safe_name(f["name"]), "w", force_zip64=True
            ) as entry:
                for block in chunks(f):
                    entry.write(block)
                    yield from sink.take()
            yield from sink.take()
    yield from sink.take()


@api.get("/projects/<int:pid>/archive")
def archive(pid):
    check_project(pid)
    ids = descendants(pid)
    items = rows(
        f"""SELECT f.*,p.name project,p.id project_id,s.name site,s.id site_id,j.title,e.number
      FROM files f JOIN jobs j ON j.id=f.job_id JOIN sites s ON j.site_id=s.id
      JOIN projects p ON p.id=s.project_id LEFT JOIN editions e ON e.id=f.edition_id
      WHERE p.id IN ({",".join("?" for _ in ids)}) ORDER BY f.id""",
        *ids,
    )
    return Response(
        stream_with_context(archive_stream(items)),
        mimetype="application/zip",
        headers={"Content-Disposition": f'attachment; filename="PrintCRM-{pid}.zip"'},
    )


@api.get("/jobs/<int:jid>/artwork")
def artwork(jid):
    job_project(jid)
    file = one(
        """SELECT f.* FROM files f LEFT JOIN editions e ON e.id=f.edition_id
        WHERE f.job_id=? AND (f.mime LIKE 'image/%' OR lower(f.name) LIKE '%.tif'
        OR lower(f.name) LIKE '%.tiff' OR lower(f.name) LIKE '%.psd')
        ORDER BY COALESCE(e.approved,0) DESC, f.purpose!='', f.mime IS NULL, f.id LIMIT 1""",
        jid,
    )
    return Response(thumbnail(file, 700), mimetype="image/jpeg") if file else Response(status=204)
