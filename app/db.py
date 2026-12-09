"""Робота з SQLite: підключення і схема таблиць."""
import os
import sqlite3
from contextlib import contextmanager

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def db_path():
    return os.environ.get("DB_PATH", os.path.join(BASE_DIR, "data.db"))


@contextmanager
def db():
    """Відкриває з'єднання, робить commit і гарантовано закриває його."""
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS api_keys (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    key_hash   TEXT NOT NULL UNIQUE,   -- зберігаємо лише SHA-256, не сам ключ
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS watchlist (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id   INTEGER NOT NULL REFERENCES api_keys(id),
    code       TEXT NOT NULL,
    target     REAL NOT NULL,
    direction  TEXT NOT NULL,          -- 'above' або 'below'
    note       TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS holdings (
    owner_id INTEGER NOT NULL REFERENCES api_keys(id),
    code     TEXT NOT NULL,
    amount   REAL NOT NULL,
    PRIMARY KEY (owner_id, code)       -- одна валюта на ключ, повторний PUT оновлює суму
);
CREATE TABLE IF NOT EXISTS request_log (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       TEXT NOT NULL,
    key_name TEXT,                     -- NULL, якщо ключ не передали або він хибний
    method   TEXT NOT NULL,
    path     TEXT NOT NULL,
    status   INTEGER NOT NULL
);
"""


def init_db():
    with db() as c:
        c.executescript(SCHEMA)
