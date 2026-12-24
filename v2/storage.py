"""Private Supabase PostgreSQL schema. SQLite is only for offline demos and tests."""

import logging
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import quote, unquote

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row


def normalize_url(value):
    # Accept either a bare URI or an assignment copied from the Connect dialog.
    url = re.sub(r"^(?:DATABASE_URL|DIRECT_URL)\s*=\s*", "", value.strip()).strip()
    if url[:1] in ('"', "'") and url.endswith(url[0]):
        url = url[1:-1]
    if not url.startswith(("postgresql://", "postgres://")):
        return url
    head, sep, host = url.rpartition("@")
    if sep and "://" in head and ":" in head.split("://", 1)[1]:
        user, password = head.split("://", 1)[1].split(":", 1)
        if password in ("[YOUR-PASSWORD]", "YOUR-PASSWORD", ""):
            raise ValueError("placeholder")
        encoded = quote(unquote(password, errors="strict"), safe="")
        url = "postgresql://" + user + ":" + encoded + "@" + host
    uri, _, query = url.partition("?")
    kept = [
        pair
        for pair in query.split("&")
        if pair
        and pair.split("=")[0]
        not in {
            "pgbouncer",
            "connection_limit",
            "pool_timeout",
            "schema",
            "statement_cache_size",
        }
    ]
    return uri + ("?" + "&".join(kept) if kept else "")


def category(exc):
    message = str(exc).lower()
    for label, terms in {
        "placeholder": ("placeholder",),
        "encoding": ("invalid percent", "utf-8", "percent-encoded"),
        "port": ("invalid integer value", "invalid port"),
        "option": ("invalid uri query parameter", "invalid connection option"),
        "noturi": ('missing "="', "expected key=value", "invalid connection string"),
        "password": (
            "password authentication failed",
            "wrong password",
            "invalid password",
        ),
        "tenant": ("tenant or user not found", "tenant not found"),
        "host": (
            "could not translate",
            "name or service",
            "resolve host",
            "getaddrinfo",
        ),
        "ipv6": ("network is unreachable", "no route to host"),
        "syntax": ("invalid", "missing", "expected", "unsupported"),
        "timeout": ("timed out", "timeout"),
        "tls": ("ssl", "certificate"),
        "capacity": ("maxclients", "too many", "pool_size"),
    }.items():
        if any(t in message for t in terms):
            return label
    return "connection"


def database_params(value):
    """Support a raw password only when a Supabase pooler is explicitly configured."""
    pooler = os.getenv("SUPABASE_POOLER_HOST", "").strip().lower()
    if pooler and not re.match(
        r"""^(?:(?:DATABASE_URL|DIRECT_URL)\s*=\s*)?["']?postgres(?:ql)?://""",
        value.strip(),
    ):
        ref = re.fullmatch(
            r"https://([a-z0-9]+)\.supabase\.co/?",
            os.getenv("SUPABASE_URL", "").strip(),
        )
        if not ref or not re.fullmatch(r"[a-z0-9-]+\.pooler\.supabase\.com", pooler):
            raise ValueError("invalid pooler configuration")
        return dict(
            host=pooler,
            user="postgres." + ref.group(1),
            password=value,
            dbname="postgres",
            port="5432",
        )
    return conninfo_to_dict(normalize_url(value))


def connect():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is required")
    try:
        params = database_params(url)
        host = params.get("host", "")
        params.pop("sslmode", None)
        params.pop("connect_timeout", None)
        ssl = "disable" if host in ("localhost", "127.0.0.1", "::1") else "require"
        return psycopg.connect(
            **params,
            connect_timeout=12,
            sslmode=ssl,
            row_factory=dict_row,
            prepare_threshold=None,
        )
    except (psycopg.Error, ValueError, IndexError) as exc:
        scheme = "uri" if url.startswith(("postgresql://", "postgres://")) else "nonuri"
        logging.warning(
            "yuanshu-db: %s %s %s", category(exc), scheme, type(exc).__name__
        )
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
            CREATE TABLE IF NOT EXISTS invites(digest TEXT PRIMARY KEY,issuer TEXT,expires TEXT);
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
