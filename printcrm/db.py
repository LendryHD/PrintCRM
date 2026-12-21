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
    if one("PRAGMA user_version")[0] > 1:
        raise RuntimeError("Требуется более новая версия PrintCRM")
    db().execute("PRAGMA journal_mode=WAL")
    db().executescript("BEGIN IMMEDIATE;\n" + SCHEMA + "\nCOMMIT;")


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
