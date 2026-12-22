"""One connection per request. All data, including the key, lives outside releases."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet
from flask import abort, current_app, g, request

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, login TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
 password TEXT NOT NULL, role TEXT NOT NULL, permissions TEXT NOT NULL,
 active INTEGER NOT NULL DEFAULT 1, change_password INTEGER NOT NULL DEFAULT 1,
 require_totp INTEGER NOT NULL DEFAULT 0, secret TEXT, last_step INTEGER DEFAULT -1
);
CREATE TABLE IF NOT EXISTS sessions (
 token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires INTEGER NOT NULL, pending TEXT, pending_until INTEGER
);
CREATE TABLE IF NOT EXISTS failures (login TEXT, ip TEXT, ts INTEGER);
CREATE INDEX IF NOT EXISTS failures_ts ON failures(ts);
CREATE TABLE IF NOT EXISTS sites (
 id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, address TEXT NOT NULL,
 description TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS jobs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, site_id INTEGER NOT NULL REFERENCES sites(id),
 title TEXT NOT NULL, description TEXT NOT NULL, location TEXT NOT NULL,
 planned TEXT, printed TEXT,
 width_mm INTEGER NOT NULL, height_mm INTEGER NOT NULL, area REAL NOT NULL,
 manual INTEGER NOT NULL, plan TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
 author INTEGER NOT NULL REFERENCES users(id), updated INTEGER NOT NULL,
 CHECK (planned IS NOT NULL OR printed IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS jobs_site ON jobs(site_id);
CREATE TABLE IF NOT EXISTS stores (
 id INTEGER PRIMARY KEY, endpoint TEXT NOT NULL, bucket TEXT NOT NULL,
 region TEXT NOT NULL, credentials TEXT NOT NULL, UNIQUE(endpoint,bucket)
);
CREATE TABLE IF NOT EXISTS settings (
 id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0,
 store_id INTEGER REFERENCES stores(id), extensions TEXT NOT NULL DEFAULT 'tif,tiff'
);
INSERT OR IGNORE INTO settings(id) VALUES(1);
CREATE TABLE IF NOT EXISTS files (
 id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL REFERENCES jobs(id),
 name TEXT NOT NULL, object_key TEXT NOT NULL UNIQUE, size INTEGER NOT NULL,
 mime TEXT, store_id INTEGER REFERENCES stores(id)
);
CREATE INDEX IF NOT EXISTS files_job ON files(job_id);
CREATE TABLE IF NOT EXISTS garbage (object_key TEXT PRIMARY KEY, store_id INTEGER REFERENCES stores(id));
PRAGMA user_version=1;
"""


# Preserve file IDs and storage keys across upgrades. Uploads for the editor stay
# private until the post and all its block references are committed together.
SCHEMA_2 = """
CREATE TABLE projects (
 id INTEGER PRIMARY KEY AUTOINCREMENT, parent_id INTEGER REFERENCES projects(id),
 owner INTEGER NOT NULL REFERENCES users(id), name TEXT NOT NULL, description TEXT NOT NULL,
 created INTEGER NOT NULL, updated INTEGER NOT NULL, version INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX projects_by_parent ON projects(parent_id);
CREATE TABLE members (
 project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 user_id INTEGER NOT NULL REFERENCES users(id), role TEXT NOT NULL CHECK(role IN ('viewer','editor')),
 accepted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(project_id,user_id)
);
ALTER TABLE sites ADD COLUMN project_id INTEGER REFERENCES projects(id);
CREATE INDEX sites_by_project ON sites(project_id);
CREATE TABLE posts (
 id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER NOT NULL REFERENCES users(id),
 kind TEXT NOT NULL CHECK(kind IN ('note','manual')), title TEXT NOT NULL, blocks TEXT NOT NULL,
 team INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL, updated INTEGER NOT NULL,
 version INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE shares (
 project_id INTEGER UNIQUE REFERENCES projects(id) ON DELETE CASCADE,
 post_id INTEGER UNIQUE REFERENCES posts(id) ON DELETE CASCADE,
 digest TEXT NOT NULL UNIQUE, token BLOB NOT NULL,
 subtree INTEGER NOT NULL, attachments INTEGER NOT NULL,
 CHECK ((project_id IS NULL) != (post_id IS NULL))
);
ALTER TABLE files RENAME TO files_v1;
CREATE TABLE files (
 id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER REFERENCES jobs(id),
 post_id INTEGER REFERENCES posts(id), uploader INTEGER REFERENCES users(id),
 created INTEGER NOT NULL DEFAULT 0,
 name TEXT NOT NULL, object_key TEXT NOT NULL UNIQUE, size INTEGER NOT NULL,
 mime TEXT, store_id INTEGER REFERENCES stores(id),
 CHECK ((job_id IS NOT NULL AND post_id IS NULL AND uploader IS NULL)
        OR (job_id IS NULL AND uploader IS NOT NULL))
);
INSERT INTO files(id,job_id,name,object_key,size,mime,store_id)
 SELECT id,job_id,name,object_key,size,mime,store_id FROM files_v1;
UPDATE sqlite_sequence SET seq=MAX(seq,COALESCE((SELECT seq FROM sqlite_sequence WHERE name='files_v1'),0))
 WHERE name='files';
DROP TABLE files_v1;
CREATE INDEX files_job ON files(job_id);
CREATE INDEX files_post ON files(post_id);
PRAGMA user_version=2;
"""

SCHEMA_3 = """
ALTER TABLE settings ADD COLUMN excel_layout TEXT;
ALTER TABLE settings ADD COLUMN excel_version INTEGER NOT NULL DEFAULT 1;
PRAGMA user_version=3;
"""


def db():
    if "db" not in g:
        conn = sqlite3.connect(
            current_app.config["DATA"] / "printcrm.sqlite3", timeout=15, isolation_level=None
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        g.db = conn
    return g.db


def close_db(_error=None):
    if conn := g.pop("db", None):
        conn.close()


def one(sql, *args):
    return db().execute(sql, args).fetchone()


def rows(sql, *args):
    return [dict(r) for r in db().execute(sql, args)]


@contextmanager
def transaction():
    connection = db()
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def initialize():
    data = current_app.config["DATA"]
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    (data / "files").mkdir(mode=0o700, exist_ok=True)
    key = data / "master.key"
    if not key.exists():
        if (data / "printcrm.sqlite3").exists():
            raise RuntimeError("Отсутствует master.key. Восстановите ключ из копии.")
        with os.fdopen(os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
            file.write(Fernet.generate_key())
    cipher()
    version = one("PRAGMA user_version")[0]
    scripts = (
        SCHEMA,
        SCHEMA_2,
        SCHEMA_3,
        Path(__file__).with_name("production.sql").read_text(encoding="utf-8"),
        Path(__file__).with_name("identity.sql").read_text(encoding="utf-8"),
    )
    if version > len(scripts):
        raise RuntimeError("Требуется более новая версия PrintCRM")
    db().execute("PRAGMA journal_mode=WAL")
    for script in scripts[version:]:
        db().executescript("BEGIN IMMEDIATE;\n" + script + "\nCOMMIT;")


def cipher():
    if "cipher" not in g:
        g.cipher = Fernet((Path(current_app.config["DATA"]) / "master.key").read_bytes())
    return g.cipher


def body():
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400, "Ожидается объект JSON")
    return data


def field(data, key, limit=200, required=False, strip=True):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > limit or "\0" in value:
        abort(400, f"Проверьте поле {key} (до {limit} символов)")
    if strip:
        value = value.strip()
    if required and not value:
        abort(400, "Заполните обязательные поля")
    return value


def boolean(data, key, default=False):
    value = data.get(key, default)
    if type(value) is not bool:
        abort(400, "Некорректный переключатель")
    return value


def existing(table, ident):
    # Table names come only from the application's route handlers.
    if type(ident) is not int or not 0 < ident < 2**63:
        abort(400, "Некорректный номер")
    row = one(f"SELECT * FROM {table} WHERE id=?", ident)
    if not row:
        abort(404, "Запись не найдена")
    return row


def check_version(row, data):
    if row["version"] != data.get("version"):
        abort(409, "Запись уже изменена. Обновите страницу перед сохранением.")
