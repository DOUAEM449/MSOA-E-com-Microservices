
import os
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

import psycopg

BASE_DIR = Path(__file__).resolve().parent
SQLITE_PATH = BASE_DIR / "db" / "inventory.db"
SCHEMA_PATH = BASE_DIR / "db" / "schema.postgres.sql"

DATABASE_URL = os.getenv("DATABASE_URL")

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

            cursor.execute("SELECT COUNT(*) FROM stock")
            existing_count = cursor.fetchone()[0]

            if existing_count != 0:
                raise RuntimeError(
                    f"PostgreSQL stock table already contains "
                    f"{existing_count} rows. Migration cancelled "
                    "to avoid overwriting existing data."
                )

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
