"""Encrypted online SQLite snapshots. Attachments and master.key remain separate."""

import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from flask import Blueprint, abort, current_app

from .auth import require
from .db import body, boolean, db, existing, one, transaction
from .files import connection, remote_errors

api = Blueprint("backups", __name__, url_prefix="/api")
MAGIC = b"PrintCRM-v1"


def key():
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=MAGIC).derive(
        (current_app.config["DATA"] / "master.key").read_bytes()
    )


def encrypt(src, dst):
    nonce = os.urandom(12)
    writer = Cipher(algorithms.AES(key()), modes.GCM(nonce)).encryptor()
    dst.write(MAGIC + nonce)
    while block := src.read(1024**2):
        dst.write(writer.update(block))
    dst.write(writer.finalize() + writer.tag)


def decrypt(source, destination):
    target = Path(destination)
    with open(source, "rb") as src, tempfile.NamedTemporaryFile(dir=target.parent) as tmp:
        if src.read(len(MAGIC)) != MAGIC:
            raise ValueError("Неверный формат копии")
        nonce = src.read(12)
        start = src.tell()
        size = src.seek(-16, 2) - start
        reader = Cipher(algorithms.AES(key()), modes.GCM(nonce, src.read(16))).decryptor()
        src.seek(start)
        while size > 0:
            block = src.read(min(size, 1024**2))
            if not block:
                raise ValueError("Неполная копия")
            size -= len(block)
            tmp.write(reader.update(block))
        tmp.write(reader.finalize())
        tmp.flush()
        os.link(tmp.name, target)


def backup():
    sid = one("SELECT backup_store FROM settings")[0]
    if not sid:
        return False
    store = existing("stores", sid)
    now = datetime.now(timezone.utc)
    name = "printcrm/backups/" + now.strftime("%Y-%m-%d_%H-%M-%S-%f") + ".sqlite3.enc"
    with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile() as out:
        path = Path(folder) / "snapshot"
        dest = sqlite3.connect(path)
        try:
            db().backup(dest)
            dest.executescript("DELETE FROM yandex_flows; DELETE FROM sessions; DELETE FROM failures;")
            if dest.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Ошибка проверки копии")
        finally:
            dest.close()
        with path.open("rb") as src:
            encrypt(src, out)
        size = out.tell()
        out.seek(0)
        with remote_errors():
            connection(store).put_object(store["bucket"], name, out, size, num_parallel_uploads=1)
    db().execute("UPDATE settings SET last_backup=? WHERE backup_store=?", (now.isoformat(), sid))
    return True


@api.get("/backup")
def status():
    require("admin")
    return dict(
        one("""SELECT backup_store,last_backup,stores.bucket,stores.endpoint
        FROM settings LEFT JOIN stores ON stores.id=settings.backup_store""")
    )


@api.put("/backup")
def enable():
    require("admin")
    enabled = boolean(body(), "enabled")
    with transaction() as conn:
        sid = one("SELECT store_id FROM settings")[0] if enabled else None
        if enabled and not sid:
            abort(400, "Сначала настройте MinIO")
        conn.execute("UPDATE settings SET backup_store=?,last_backup=NULL", (sid,))
    return status()


@api.post("/backup")
def manual():
    require("admin")
    if not backup():
        abort(400, "Сначала включите резервирование")
    return status()
