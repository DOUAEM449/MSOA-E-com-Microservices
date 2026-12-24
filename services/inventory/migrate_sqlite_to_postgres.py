import os
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

import psycopg

BASE_DIR = Path(__file__).resolve().parent
SQLITE_PATH = BASE_DIR / "db" / "inventory.db"
SCHEMA_PATH = BASE_DIR / "db" / "schema.postgres.sql"

DATABASE_URL = os.getenv("DATABASE_URL")

# updated_at of the rows of db/seed.postgres.sql
INITIAL_DATE = datetime(2026, 11, 4, 10, tzinfo=timezone.utc)

def convert_timestamp(value):
    """Convert SQLite timestamp to a timezone-aware UTC datetime."""
    timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))

    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)

    return timestamp

def migrate():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL environment variable is missing")

    if not SQLITE_PATH.exists():
        raise FileNotFoundError(f"SQLite database not found: {SQLITE_PATH}")

    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(f"PostgreSQL schema not found: {SCHEMA_PATH}")

    # Read existing SQLite data.
    sqlite_conn = sqlite3.connect(str(SQLITE_PATH))
    try:
        rows = sqlite_conn.execute(
            """
            SELECT product_id, quantity, updated_at
            FROM stock
            ORDER BY product_id
            """
        ).fetchall()
    finally:
        sqlite_conn.close()

    if not rows:
        raise RuntimeError("No stock records found in SQLite")

    # Create PostgreSQL table and migrate data in one transaction.
    with psycopg.connect(DATABASE_URL) as pg_conn:
        with pg_conn.cursor() as cursor:
            cursor.execute(SCHEMA_PATH.read_text(encoding="utf-8"))

            # The service inserts the initial stock on its first start. Replace it only
            # while nobody has used it: every row still has the initial date.
            cursor.execute("LOCK TABLE stock IN EXCLUSIVE MODE")
            cursor.execute(
                "SELECT COUNT(*) FROM stock WHERE updated_at <> %s", (INITIAL_DATE,)
            )
            changed = cursor.fetchone()[0]

            if changed != 0:
                raise RuntimeError(
                    f"PostgreSQL stock already contains {changed} modified rows. "
                    "Migration cancelled to avoid overwriting existing data."
                )
            cursor.execute("DELETE FROM stock")

            for product_id, quantity, updated_at in rows:
                cursor.execute(
                    """
                    INSERT INTO stock (product_id, quantity, updated_at)
                    VALUES (%s, %s, %s)
                    """,
                    (
                        product_id,
                        quantity,
                        convert_timestamp(updated_at),
                    ),
                )

        # psycopg commits automatically when the connection context exits
        # successfully.

    print(f"Migration successful: {len(rows)} products transferred.")

if __name__ == "__main__":
    migrate()
