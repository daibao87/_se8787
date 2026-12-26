"""SQLite 連線、交易與操作紀錄。"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import abort, current_app, g

from .clock import stamp


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"], isolation_level=None, timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def query(sql, *args):
    return get_db().execute(sql, args).fetchall()


def one(sql, *args):
    return get_db().execute(sql, args).fetchone()


def one_or_404(sql, *args):
    row = one(sql, *args)
    if row is None:
        abort(404)
    return row


def execute(sql, *args):
    return get_db().execute(sql, args)


@contextmanager
def transaction():
    """BEGIN IMMEDIATE 會先取得寫入鎖，「檢查名額」到「寫入」之間不會被別人插隊。"""
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def log(action, detail, user_id=None):
    if user_id is None and g.get("user"):
        user_id = g.user["id"]
    execute(
        "INSERT INTO audit_log (at, user_id, action, detail) VALUES (?, ?, ?, ?)",
        stamp(), user_id, action, detail,
    )  # fmt: skip


def create_tables():
    get_db().executescript((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))


def init_app(app):
    @app.teardown_appcontext
    def close(_error):
        db = g.pop("db", None)
        if db is not None:
            db.close()
