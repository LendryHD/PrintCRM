"""Private attachments. Each object remembers the storage target used at upload."""

import ipaddress
import json
import re
import secrets
import time
from contextlib import contextmanager
from urllib.parse import quote, urlsplit

import urllib3
from flask import Blueprint, Response, abort, current_app, g, request, send_file
from minio import Minio
from minio.error import MinioException, S3Error

from .access import check_file, job_project
from .auth import authenticate, require
from .db import body, boolean, cipher, db, existing, field, one, rows, transaction
from .records import log, stash

api = Blueprint("files", __name__, url_prefix="/api")
REMOTE_ERRORS = (MinioException, urllib3.exceptions.HTTPError, OSError, ValueError)


def attachments(jid):
    return rows(
        """SELECT id,name,size,mime,edition_id,purpose,store_id IS NOT NULL AS cloud FROM files
                WHERE job_id=? ORDER BY id""",
        jid,
    )


def connection(store):
    url = urlsplit(store["endpoint"])
    access, secret = json.loads(cipher().decrypt(store["credentials"]))
    return Minio(
        url.netloc,
        access_key=access,
        secret_key=secret,
        secure=url.scheme == "https",
        region=store["region"],
        http_client=urllib3.PoolManager(
            timeout=urllib3.Timeout(connect=5, read=90), retries=False, cert_reqs="CERT_REQUIRED"
        ),
    )


@contextmanager
def remote_errors():
    try:
        yield
    except REMOTE_ERRORS:
        abort(502, "Хранилище недоступно. Проверьте адрес API MinIO, бакет, регион и права ключа.")


def target():
    return one("""SELECT s.id, s.enabled, s.store_id, s.extensions, c.id AS target_id, c.endpoint, c.bucket, c.region, c.credentials
               FROM settings s LEFT JOIN stores c ON c.id=s.store_id WHERE s.id=1""")


@api.get("/storage")
def settings():
    require("admin")
    result = dict(target())
    result.pop("credentials")
    result["pending"] = one("SELECT count(*) FROM garbage")[0]
    return result


def endpoint(value):
    try:
        url = urlsplit(value)
        host = url.hostname
        port = url.port
    except ValueError:
        abort(400, "Проверьте адрес API MinIO")
    if (
        url.scheme not in ("http", "https")
        or not host
        or url.username is not None
        or url.path not in ("", "/")
        or url.query
        or url.fragment
        or not re.fullmatch(r"[a-z0-9._:-]+", host)
    ):
        abort(400, "Укажите адрес API с протоколом, без пути и ключей")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_unspecified or ip.is_multicast:
            abort(400, "Недопустимый адрес хранилища")
        private = ip.is_private
    except ValueError:
        private = host == "localhost"
    if url.scheme == "http" and not private:
        abort(400, "Используйте HTTPS для внешних хранилищ")
    address = f"[{host}]" if ":" in host else host
    return f"{url.scheme}://{address}" + (f":{port}" if port else "")


@api.put("/storage")
def configure():
    require("admin")
    data = body()
    if not boolean(data, "enabled"):
        db().execute("UPDATE settings SET enabled=0 WHERE id=1")
        return settings()
    url = endpoint(field(data, "endpoint", 300, True))
    bucket = field(data, "bucket", 63, True)
    region = field(data, "region", 64) or "us-east-1"
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket) or not re.fullmatch(
        r"[a-zA-Z0-9-]+", region
    ):
        abort(400, "Проверьте название бакета и регион")
    extensions = {
        s.lstrip(".").lower() for s in re.split(r"[,;\s]+", field(data, "extensions", 500, True)) if s
    }
    if not extensions or not all(re.fullmatch(r"[a-z0-9]{1,16}", ext) for ext in extensions):
        abort(400, "Введите расширения через запятую, например tif, tiff")
    access = field(data, "access", 200)
    secret = field(data, "secret", 500, strip=False)
    old = one("SELECT * FROM stores WHERE endpoint=? AND bucket=?", url, bucket)
    if access and secret:
        credentials = cipher().encrypt(json.dumps([access, secret]).encode())
    elif not access and not secret and old and old["id"] == target()["store_id"]:
        credentials = old["credentials"]
    else:
        abort(400, "Укажите оба ключа для этого хранилища")
    # Validate exactly the operations the application uses. Do not list the bucket.
    key = "printcrm/check-" + secrets.token_hex(16)
    with remote_errors():
        from io import BytesIO

        client = connection({"endpoint": url, "region": region, "credentials": credentials})
        client.put_object(bucket, key, BytesIO(b"ok"), 2)
        try:
            response = client.get_object(bucket, key)
            try:
                if response.read(2) != b"ok":
                    abort(502, "Не удалось проверить чтение из MinIO")
            finally:
                response.close()
                response.release_conn()
        finally:
            client.remove_object(bucket, key)
    with transaction() as conn:
        conn.execute(
            """INSERT INTO stores(endpoint,bucket,region,credentials) VALUES (?,?,?,?)
                     ON CONFLICT(endpoint,bucket) DO UPDATE SET credentials=excluded.credentials,
                     region=excluded.region""",
            (url, bucket, region, credentials),
        )
        sid = one("SELECT id FROM stores WHERE endpoint=? AND bucket=?", url, bucket)[0]
        conn.execute(
            "UPDATE settings SET enabled=1,store_id=?,extensions=? WHERE id=1",
            (sid, ",".join(sorted(extensions))),
        )
    return settings()


def path(key):
    return current_app.config["DATA"] / "files" / key.rsplit("/", 1)[-1]


def media_mime(header):
    if header[4:8] == b"ftyp" and header[8:12] in (
        b"isom",
        b"iso2",
        b"iso4",
        b"iso5",
        b"iso6",
        b"mp41",
        b"mp42",
        b"avc1",
        b"M4V ",
        b"dash",
        b"MSNV",
    ):
        return "video/mp4"
    if header.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in header.lower():
        return "video/webm"
    if header.startswith(b"OggS"):
        return "video/ogg"

    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return "image/webp"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"


class Upload:
    """Capture only the file signature while streaming the request body."""

    def __init__(self):
        self.head = b""
        self.total = 0

    def read(self, size):
        chunk = request.stream.read(size)
        self.total += len(chunk)
        if len(self.head) < 128:
            self.head += chunk[: 128 - len(self.head)]
        return chunk


@api.put("/jobs/<int:jid>/files")
@api.put("/posts/uploads")
def upload(jid=None):
    require("upload")
    if jid is not None:
        job_project(jid, write=True)
    else:
        cleanup_drafts()
    request.max_content_length = current_app.config["FILE_LIMIT"]
    size = request.content_length
    if not size:
        abort(400, "Файл пуст или неизвестен его размер")
    if size > request.max_content_length:
        abort(413)
    name = request.args.get("name", "").strip()
    if not name or len(name.encode()) > 255 or re.search(r"[\x00-\x1f\x7f/\\]", name) or name in (".", ".."):
        abort(400, "Недопустимое или слишком длинное имя файла")
    store = target()
    ext = name.rpartition(".")[2].lower() if "." in name else ""
    sid = store["store_id"] if store["enabled"] and ext in store["extensions"].split(",") else None
    key = "printcrm/" + secrets.token_hex(24)
    stream = Upload()
    try:
        if sid:
            with remote_errors():
                connection(store).put_object(
                    store["bucket"], key, stream, size, part_size=8 * 1024**2, num_parallel_uploads=1
                )
        else:
            with path(key).open("xb") as file:
                while chunk := stream.read(1024 * 1024):
                    file.write(chunk)
        if size != stream.total:
            abort(400, "Передача файла прервана")
        with transaction() as conn:
            # Uploads may be long. Recheck membership and session at commit time.
            authenticate()
            require("upload")
            if jid is not None:
                job_project(jid, write=True)
                edition = request.args.get("edition", type=int)
                purpose = request.args.get("purpose", "")
                if purpose not in ("", "before", "after"):
                    abort(400)
                if edition is not None and existing("editions", edition)["job_id"] != jid:
                    abort(404)
                log("jobs", jid, "Загружен файл " + name)
            else:
                edition, purpose = None, ""
            mime = media_mime(stream.head)
            fid = conn.execute(
                """INSERT INTO files(job_id,name,object_key,size,mime,store_id,uploader,created,edition_id,purpose)
                               VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    jid,
                    name,
                    key,
                    size,
                    mime,
                    sid,
                    None if jid is not None else g.user["id"],
                    int(time.time()),
                    edition,
                    purpose,
                ),
            ).lastrowid
    except Exception:
        if sid:
            db().execute("INSERT OR IGNORE INTO garbage VALUES(?,?)", (key, sid))
        else:
            path(key).unlink(missing_ok=True)
        raise
    return {"id": fid, "name": name, "size": size, "mime": mime, "cloud": bool(sid)}


def download_chunks(obj):
    try:
        yield from obj.stream(256 * 1024)
    finally:
        obj.close()
        obj.release_conn()


@api.get("/files/<int:fid>")
def download(fid):
    file = existing("files", fid)
    check_file(file)
    return serve(file)


def serve(file):
    preview = bool(file["mime"]) and request.args.get("preview") == "1"
    mime = file["mime"] if preview else "application/octet-stream"
    key = file["object_key"]
    if file["store_id"]:
        store = existing("stores", file["store_id"])
        size = file["size"]
        start, end = 0, size
        partial = "Range" in request.headers and request.method == "GET"
        if partial:
            span = request.range.range_for_length(size) if request.range else None
            if not span:
                return Response(status=416, headers={"Content-Range": f"bytes */{size}"})
            start, end = span
        if request.method == "HEAD":
            response = Response(mimetype=mime)
        else:
            with remote_errors():
                obj = connection(store).get_object(
                    store["bucket"], key, offset=start, length=end - start if partial else 0
                )
            response = Response(download_chunks(obj), mimetype=mime)
            response.call_on_close(obj.close)
        if partial:
            response.status_code = 206
            response.headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
        response.content_length = end - start
        mode = "inline" if preview else "attachment"
        response.headers["Content-Disposition"] = f"{mode}; filename*=UTF-8''{quote(file['name'], safe='')}"
    else:
        if not path(key).is_file():
            abort(404, "Файл отсутствует на диске")
        response = send_file(path(key), mimetype=mime, download_name=file["name"], as_attachment=not preview)
    response.headers["Accept-Ranges"] = "bytes"
    response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


def discard(column, ident):
    # Queue deletion transactionally so a transient storage failure is recoverable.
    db().execute(f"INSERT INTO garbage SELECT object_key,store_id FROM files WHERE {column}=?", (ident,))
    db().execute(f"DELETE FROM files WHERE {column}=?", (ident,))


def cleanup_drafts():
    with transaction():
        old = rows(
            "SELECT id FROM files WHERE job_id IS NULL AND post_id IS NULL AND created<? LIMIT 100",
            int(time.time()) - 86400,
        )
        for item in old:
            discard("id", item["id"])
    if old:
        collect()


def collect():
    for item in rows("SELECT * FROM garbage LIMIT 100"):
        key = item["object_key"]
        try:
            if item["store_id"]:
                store = existing("stores", item["store_id"])
                try:
                    connection(store).remove_object(store["bucket"], key)
                except S3Error as exc:
                    if exc.code != "NoSuchKey":
                        raise
            else:
                path(key).unlink(missing_ok=True)
        except REMOTE_ERRORS:
            current_app.logger.warning("Отложено удаление вложения из хранилища")
            continue
        db().execute("DELETE FROM garbage WHERE object_key=?", (key,))


@api.post("/storage/cleanup")
def cleanup():
    require("admin")
    collect()
    return settings()


@api.delete("/files/<int:fid>")
def delete(fid):
    with transaction():
        file = existing("files", fid)
        check_file(file, write=True)
        if file["post_id"]:
            abort(409, "Удалите блок вложения в редакторе публикации")
        if file["job_id"]:
            require("delete")
            log("jobs", file["job_id"], "Удалён файл " + file["name"])
            stash("files", fid)
        else:
            discard("id", fid)
    collect()
    return {"ok": True}
