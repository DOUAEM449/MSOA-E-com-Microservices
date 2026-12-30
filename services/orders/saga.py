"""Order placement Saga, orchestrated by Orders (Lab 8). Design shared with Amal's
Inventory: reserve and release carry the order id, so repeating them changes nothing.

    STARTED -> reserve stock (Inventory) -> save order (Orders) -> COMPLETED
    a step fails, or the order is cancelled -> COMPENSATING -> release stock -> COMPENSATED
    a cancelled order is then refunded by Payments, see refunds.py

The state is in PostgreSQL. If Orders crashes or Inventory is down, recover()
finishes the compensation later, from any replica.
"""

import logging
from typing import Optional

import psycopg
from psycopg.types.json import Jsonb

import outbox
import refunds
from database import Database

logger = logging.getLogger(__name__)


class SagaAborted(Exception):
    """The saga was already compensated: the order must not be saved."""


def start(database: Database, order_id: str, items: list) -> None:
    with database.connection() as connection:
        connection.execute(
            "INSERT INTO order_sagas (order_id, state, items) VALUES (%s, 'STARTED', %s)",
            (order_id, Jsonb(items)),
        )


def complete(connection: psycopg.Connection, order_id: str) -> None:
    """Called in the transaction that saves the order: both succeed or neither."""
    updated = connection.execute(
        "UPDATE order_sagas SET state = 'COMPLETED', updated_at = now()"
        " WHERE order_id = %s AND state = 'STARTED'",
        (order_id,),
    )
    if updated.rowcount != 1:
        raise SagaAborted(order_id)


def begin_cancellation(
    connection: psycopg.Connection, order_id: str, previous_status: str
) -> bool:
    """False for orders older than the Saga: Inventory has no reservation for them."""
    updated = connection.execute(
        "UPDATE order_sagas SET state = 'COMPENSATING', cancelled_from = %s,"
        " updated_at = now() WHERE order_id = %s AND state = 'COMPLETED'",
        (previous_status, order_id),
    )
    return updated.rowcount == 1


def undo_cancellation(connection: psycopg.Connection, order_id: str) -> None:
    connection.execute(
        "UPDATE order_sagas SET state = 'COMPLETED', cancelled_from = NULL,"
        " updated_at = now() WHERE order_id = %s AND state = 'COMPENSATING'",
        (order_id,),
    )


def compensated(database: Database, order_id: str) -> None:
    with database.connection() as connection:
        saga = connection.execute(
            "UPDATE order_sagas SET state = 'COMPENSATED', updated_at = now()"
            " WHERE order_id = %s AND state IN ('STARTED', 'COMPENSATING')"
            " RETURNING cancelled_from",
            (order_id,),
        ).fetchone()
        if saga is not None and saga["cancelled_from"] is not None:
            outbox.add_event(
                connection, "OrderStatusChanged", order_id,
                {"from": saga["cancelled_from"], "to": "CANCELLED"},
            )
            refunds.request(connection, order_id)


async def compensate(database: Database, inventory, order_id: str) -> bool:
    """Release what the order reserved. Return False if it must be retried."""
    try:
        with database.connection() as connection:
            saga = connection.execute(
                "UPDATE order_sagas SET state = 'COMPENSATING', updated_at = now()"
                " WHERE order_id = %s AND state IN ('STARTED', 'COMPENSATING')"
                " RETURNING items",
                (order_id,),
            ).fetchone()
        if saga is None:
            return False  # completed or compensated meanwhile
        await inventory.release(saga["items"], order_id)
        compensated(database, order_id)
        return True
    except Exception:
        logger.exception("Compensation of order %s failed, will retry", order_id)
        return False


async def recover(database: Database, inventory, min_age_seconds: int = 30) -> None:
    """Compensate the sagas that stopped halfway."""
    with database.connection() as connection:
        rows = connection.execute(
            "SELECT order_id FROM order_sagas"
            " WHERE state IN ('STARTED', 'COMPENSATING')"
            " AND updated_at <= now() - make_interval(secs => %s)"
            " ORDER BY updated_at LIMIT 100",
            (min_age_seconds,),
        ).fetchall()
    for row in rows:
        if await compensate(database, inventory, row["order_id"]):
            logger.info("Saga of order %s compensated by recovery", row["order_id"])
