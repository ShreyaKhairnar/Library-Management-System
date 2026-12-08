"""Thin MySQL helper layer built on PyMySQL (pure Python, easy on Windows)."""
import pymysql
from flask import g

import config


def get_db():
    if "db" not in g:
        g.db = pymysql.connect(
            host=config.DB_HOST,
            port=config.DB_PORT,
            user=config.DB_USER,
            password=config.DB_PASSWORD,
            database=config.DB_NAME,
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=False,
        )
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql, args=(), one=False):
    """Run a SELECT. Returns a list of dicts, or a single dict/None if one=True.
    Note: args is always passed (even empty) so '%%' escapes behave consistently."""
    with get_db().cursor() as cur:
        cur.execute(sql, args)
        rows = cur.fetchone() if one else cur.fetchall()
    get_db().commit()          # end the read transaction (fresh snapshot next time)
    return rows


def execute(sql, args=()):
    """Run INSERT/UPDATE/DELETE and commit. Returns (lastrowid, rowcount)."""
    db = get_db()
    try:
        with db.cursor() as cur:
            cur.execute(sql, args)
            result = (cur.lastrowid, cur.rowcount)
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise
