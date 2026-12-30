"""Lab 8: copy the Analytics events from the SQLite file to PostgreSQL.

    python migrate_sqlite_to_postgres.py [path/to/analytics.db]

Can be run again safely: an event already in PostgreSQL is left untouched.
"""

import json
import sqlite3
import sys
from pathlib import Path

from psycopg.types.json import Jsonb

import database


def migrate(path):
    source = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = source.execute(
            "SELECT event_id, event_type, source, occurred_at, order_id,"
            " event_data, received_at || '+00' FROM events"
        ).fetchall()
    finally:
        source.close()

    database.init_db()
    try:
        with database.get_db() as conn, conn.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO events VALUES (%s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (event_id) DO NOTHING",
                [(*row[:5], Jsonb(json.loads(row[5])), row[6]) for row in rows],
            )
            found = conn.execute(
                "SELECT count(*) AS n FROM events WHERE event_id = ANY(%s)",
                ([row[0] for row in rows],),
            ).fetchone()["n"]
            if found != len(rows):
                raise SystemExit(f"Mismatch, nothing saved: {len(rows)} != {found}")
    finally:
        database.close_db()
    print(f"SQLite: {len(rows)} events. PostgreSQL: {found} of them.")


if __name__ == "__main__":
    default = Path(__file__).resolve().parent / "db" / "analytics.db"
    migrate(sys.argv[1] if len(sys.argv) > 1 else default)
