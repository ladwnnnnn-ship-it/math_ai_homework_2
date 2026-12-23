"""Private Supabase PostgreSQL schema. SQLite is only for offline demos and tests."""

import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager, closing

import psycopg
from psycopg.rows import dict_row
from psycopg.conninfo import conninfo_to_dict


def connect():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is required")
    try:
        host = conninfo_to_dict(url).get("host", "")
        ssl = "disable" if host in ("localhost", "127.0.0.1", "::1") else "require"
        return psycopg.connect(
            url,
            connect_timeout=12,
            sslmode=ssl,
            row_factory=dict_row,
            prepare_threshold=None,
        )
    except psycopg.Error:
        raise RuntimeError(
            "Cannot connect to PostgreSQL. Check DATABASE_URL and pooler."
        ) from None


class Queries:
    def __init__(self, conn, pg):
        self.conn = conn
        self.pg = pg

    def execute(self, sql, params=()):
        return self.conn.execute(sql.replace("?", "%s") if self.pg else sql, params)


@contextmanager
def db():
    if os.getenv("MATH_DEMO") == "1" or os.getenv("MATH_TEST_SQLITE") == "1":
        if os.getenv("RENDER"):
            raise RuntimeError("SQLite demo is disabled on Render")
        with (
            closing(
                sqlite3.connect(os.getenv("MATH_DB", "demo.sqlite3"), timeout=10)
            ) as con,
            con,
        ):
            con.row_factory = sqlite3.Row
            con.executescript("""
            CREATE TABLE IF NOT EXISTS students(owner TEXT,id TEXT PRIMARY KEY,name TEXT);
            CREATE TABLE IF NOT EXISTS records(owner TEXT,student TEXT,id TEXT PRIMARY KEY,
              day TEXT,mode TEXT,confirmed INTEGER,version INTEGER,body TEXT,created TEXT);
            CREATE INDEX IF NOT EXISTS timeline ON records(owner,student,day,created);
            CREATE TABLE IF NOT EXISTS usage(owner TEXT,day TEXT,n INTEGER,PRIMARY KEY(owner,day));
            CREATE TABLE IF NOT EXISTS learner_tokens(student TEXT PRIMARY KEY,digest TEXT UNIQUE,expires TEXT);
            """)
            yield Queries(con, False)
    else:
        with connect() as con:
            con.execute("SET LOCAL search_path TO pg_catalog, yuanshu")
            yield Queries(con, True)


def migrate():
    with connect() as con:
        con.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
    print("yuanshu schema ready")


if __name__ == "__main__":
    migrate()
