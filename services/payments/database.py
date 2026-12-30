"""
Lab 8 - PostgreSQL access of the Payments service (it was SQLite before).

All replicas use the same database server, so UNIQUE(order_id) forbids paying
an order twice whatever the replica that receives the request.
"""

import os

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# Port 5436 is where compose.yaml publishes payments-db on this machine.
DEFAULT_DATABASE_URL = "postgresql://payments:payments@127.0.0.1:5436/payments"

# updated_at tells how long a payment has been PENDING (see payments_service.py).
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS payments (
    id         TEXT PRIMARY KEY,
    order_id   TEXT NOT NULL UNIQUE,
    amount     NUMERIC(12,2) NOT NULL CHECK (amount >= 0),
    method     TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('SUCCESS','FAILED','PENDING','REFUNDED')),
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Events waiting to be sent to Kafka (see events.py).
CREATE TABLE IF NOT EXISTS payments_outbox (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event      JSONB NOT NULL
);
"""

# Arbitrary key: only one replica at a time creates the tables.
_SCHEMA_LOCK = 8085


def database_url() -> str:
    return os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


def create_schema(conn) -> None:
    """Create the tables if needed. The lock is released at the end of the transaction."""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK,))
    conn.execute(SCHEMA_SQL)
    # Lab 9: who paid, for the databases created in Lab 8. ALTER TABLE locks the
    # table even with IF NOT EXISTS, and the autoscaler starts Pods at peak hours:
    # it runs only when the column is really missing.
    has_user_id = conn.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'payments' AND column_name = 'user_id'
        """
    ).fetchone()
    if has_user_id is None:
        conn.execute("ALTER TABLE payments ADD COLUMN user_id TEXT")


def open_pool(url: str) -> ConnectionPool:
    """
    Open the connection pool and create the tables.

    `with pool.connection() as conn:` commits at the end of the block, or rolls
    back on an exception. Each connection is checked before use, so the service
    recovers by itself after a restart of PostgreSQL.
    """
    pool = ConnectionPool(
        url,
        min_size=1,
        max_size=10,
        timeout=5,
        kwargs={"row_factory": dict_row, "connect_timeout": 5},
        check=ConnectionPool.check_connection,
        open=False,
    )
    try:
        pool.open(wait=True, timeout=30)
        with pool.connection() as conn:
            create_schema(conn)
    except BaseException:
        pool.close()
        raise
    return pool
