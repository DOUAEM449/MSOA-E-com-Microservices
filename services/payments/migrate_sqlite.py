"""
Lab 8 (Q7) - Copy the payments of a SQLite file to PostgreSQL.

    python migrate_sqlite.py                      # db/payments.db
    python migrate_sqlite.py /sqlite/payments.db  # another file

The target is DATABASE_URL (see database.py).

- The SQLite file is opened read-only.
- Everything is copied in one transaction: all the rows, or none.
- Running it again is safe: a payment already copied is left as it is in
  PostgreSQL, where it may have been refunded since.
"""

import sqlite3
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import psycopg

from database import create_schema, database_url

DEFAULT_SOURCE = Path(__file__).resolve().parent / "db" / "payments.db"


def read_sqlite(path: Path) -> list:
    if not path.is_file():
        raise SystemExit(f"SQLite file not found: {path}")
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT id, order_id, amount, method, status, created_at FROM payments"
        ).fetchall()
    finally:
        conn.close()
    return [_convert(row) for row in rows]


def _convert(row: tuple) -> tuple:
    """REAL -> NUMERIC and ISO text -> timestamp with time zone (UTC)."""
    payment_id, order_id, amount, method, status, created_at = row
    created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    cents = Decimal(str(amount)).quantize(Decimal("0.01"))
    return payment_id, order_id, cents, method, status, created


def migrate(source: Path, target_url: str) -> tuple:
    """Return (rows read, rows copied). Raises if a row conflicts with PostgreSQL."""
    rows = read_sqlite(source)
    copied = 0
    with psycopg.connect(target_url, connect_timeout=5) as conn:  # one transaction
        create_schema(conn)
        for row in rows:
            copied += conn.execute(
                """
                INSERT INTO payments (id, order_id, amount, method, status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                row,
            ).rowcount
            same = conn.execute(
                """
                SELECT 1 FROM payments
                WHERE id = %s AND order_id = %s AND amount = %s
                  AND method = %s AND created_at = %s
                """,
                (row[0], row[1], row[2], row[3], row[5]),
            ).fetchone()
            if same is None:
                raise RuntimeError(
                    f"Payment {row[0]} (order {row[1]}) conflicts with another "
                    "payment in PostgreSQL. Nothing was copied."
                )
    return len(rows), copied


if __name__ == "__main__":
    source_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SOURCE
    read, copied = migrate(source_path, database_url())
    print(f"SQLite     : {source_path} ({read} payments read)")
    print(f"PostgreSQL : {copied} copied, {read - copied} already there")
