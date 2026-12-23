"""Data access layer of Analytics: PostgreSQL (Lab 8, replaces the SQLite file)."""

import os

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

DATABASE_URL = os.getenv(
    "ANALYTICS_DATABASE_URL",
    "postgresql://analytics:analytics@127.0.0.1:5435/analytics",
)

_pool = None


def get_db():
    """`with get_db() as conn:` is one transaction, on a connection of the pool."""
    return _pool.connection()


def init_db(database_url=None):
    global _pool
    _pool = ConnectionPool(
        database_url or DATABASE_URL,
        min_size=1,
        max_size=5,
        timeout=5.0,
        kwargs={"row_factory": dict_row, "connect_timeout": 5},
        check=ConnectionPool.check_connection,
        open=False,
    )
    try:
        _pool.open(wait=True, timeout=30.0)
        with get_db() as conn:
            # Replicas starting together create the table one after the other.
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('analytics-schema'))")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    source TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    order_id TEXT NOT NULL,
                    event_data JSONB NOT NULL,
                    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
                );
                CREATE INDEX IF NOT EXISTS idx_events_order_id ON events(order_id);
                CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
            """)
    except Exception:
        close_db()
        raise


def close_db():
    if _pool is not None:
        _pool.close()


def save_event(event):
    required = [
        "eventId", "eventType", "source",
        "occurredAt", "orderId", "data"
    ]

    if not isinstance(event, dict):
        raise ValueError("Event must be a JSON object")

    if not all(key in event for key in required):
        raise ValueError("Invalid event envelope")

    if not isinstance(event["data"], dict):
        raise ValueError("Event data must be an object")

    with get_db() as conn:
        cursor = conn.execute("""
            INSERT INTO events (
                event_id, event_type, source, occurred_at, order_id, event_data
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (event_id) DO NOTHING
        """, (
            event["eventId"],
            event["eventType"],
            event["source"],
            event["occurredAt"],
            event["orderId"],
            Jsonb(event["data"]),
        ))
        return cursor.rowcount == 1
