"""PostgreSQL access of the Auth service (Lab 8).

AUTH_DATABASE_URL selects the database. Every replica of the service connects to
the same one, so they all see the same users and the same sessions.
"""
import os
from contextlib import contextmanager
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

DB_DIR = Path(__file__).resolve().parent / "db"
DEFAULT_URL = "postgresql://auth:auth@127.0.0.1:5437/auth"

# Any constant works: it only has to be the same in every replica.
_INIT_LOCK = 8081

_pool = None


def database_url() -> str:
    return os.getenv("AUTH_DATABASE_URL", DEFAULT_URL)


def open_pool() -> None:
    global _pool
    if _pool is None:
        pool = ConnectionPool(
            database_url(),
            min_size=1,
            max_size=10,
            timeout=5,  # seconds to wait for a connection before answering 503
            kwargs={"row_factory": dict_row, "connect_timeout": 5},
            check=ConnectionPool.check_connection,  # replaces connections broken by a DB restart
            open=False,
        )
        try:
            pool.open(wait=True, timeout=30)  # the database may still be starting
        except Exception:
            pool.close()
            raise
        _pool = pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def transaction():
    """One connection, one transaction: commit on success, rollback on error."""
    if _pool is None:
        raise RuntimeError("Database pool is not open")
    with _pool.connection() as conn:
        yield conn


def initialize_database() -> None:
    """Create the tables, and the demo account when there is no user yet."""
    with transaction() as conn:
        # Several replicas can start together: only one initializes at a time.
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_INIT_LOCK,))
        conn.execute((DB_DIR / "schema.postgres.sql").read_text(encoding="utf-8"))
        if conn.execute("SELECT NOT EXISTS (SELECT 1 FROM users) AS empty").fetchone()["empty"]:
            conn.execute((DB_DIR / "seed.sql").read_text(encoding="utf-8"))
