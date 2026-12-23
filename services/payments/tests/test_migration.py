"""Lab 8 (Q7) - Copy of the SQLite payments to PostgreSQL."""

import sqlite3
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from migrate_sqlite import DEFAULT_SOURCE, migrate

SQLITE_SCHEMA = (DEFAULT_SOURCE.parent / "schema.sql").read_text(encoding="utf-8")


def sqlite_file(tmp_path: Path, *rows: tuple) -> Path:
    path = tmp_path / "payments.db"
    conn = sqlite3.connect(path)
    conn.executescript(SQLITE_SCHEMA)
    conn.executemany("INSERT INTO payments VALUES (?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return path


def query(db_url: str, sql: str) -> list:
    with psycopg.connect(db_url) as conn:
        return conn.execute(sql).fetchall()


def test_provided_database_is_copied(db_url: str) -> None:
    assert migrate(DEFAULT_SOURCE, db_url) == (1, 1)
    assert query(
        db_url,
        "SELECT id, order_id, amount, method, status, "
        "to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"') "
        "FROM payments",
    ) == [
        ("payment-demo-001", "order-demo-001", Decimal("199.00"), "CARD", "SUCCESS",
         "2026-11-01T10:01:00Z")
    ]


def test_second_run_keeps_the_newer_status(db_url: str) -> None:
    migrate(DEFAULT_SOURCE, db_url)
    with psycopg.connect(db_url) as conn:
        conn.execute("UPDATE payments SET status = 'REFUNDED'")
    assert migrate(DEFAULT_SOURCE, db_url) == (1, 0)
    assert query(db_url, "SELECT status FROM payments") == [("REFUNDED",)]


def test_amounts_become_exact(db_url: str, tmp_path: Path) -> None:
    source = sqlite_file(
        tmp_path,
        ("p1", "o1", 0.1, "CARD", "SUCCESS", "2026-11-01T10:00:00Z"),
        ("p2", "o2", 0.2, "CARD", "SUCCESS", "2026-11-01T10:00:00Z"),
    )
    migrate(source, db_url)
    assert query(db_url, "SELECT sum(amount) FROM payments") == [(Decimal("0.30"),)]


def test_conflict_copies_nothing(db_url: str, tmp_path: Path) -> None:
    migrate(DEFAULT_SOURCE, db_url)
    source = sqlite_file(
        tmp_path,
        ("p1", "o1", 10, "CARD", "SUCCESS", "2026-11-01T10:00:00Z"),
        ("other-id", "order-demo-001", 199, "CARD", "SUCCESS", "2026-11-01T10:00:00Z"),
    )
    with pytest.raises(RuntimeError, match="conflicts"):
        migrate(source, db_url)
    assert query(db_url, "SELECT count(*) FROM payments") == [(1,)]
