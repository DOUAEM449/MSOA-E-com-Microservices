"""Order placement Saga, orchestrated by Orders.

STARTED -> reserve stock (Inventory) -> save order -> COMPLETED
On failure: release stock -> COMPENSATED. If the release fails, the saga stays
STARTED/COMPENSATING and is retried by recover().
"""
import json
import logging

from fastapi import HTTPException

from database import DatabasePath, get_connection

logger = logging.getLogger(__name__)


def start(database_path: DatabasePath, order_id: str, items: list) -> None:
    with get_connection(database_path) as connection:
        connection.execute(
            "INSERT INTO order_sagas (order_id, state, items) VALUES (?, 'STARTED', ?)",
            (order_id, json.dumps(items)),
        )


def finish(database_path: DatabasePath, order_id: str, state: str) -> None:
    with get_connection(database_path) as connection:
        connection.execute(
            "UPDATE order_sagas SET state = ? WHERE order_id = ?", (state, order_id)
        )


def reservation_id(database_path: DatabasePath, order_id: str) -> str:
    """Orders created before the Saga have no reservation: release by items."""
    with get_connection(database_path) as connection:
        row = connection.execute(
            "SELECT 1 FROM order_sagas WHERE order_id = ?", (order_id,)
        ).fetchone()
    return order_id if row else ""


async def compensate(database_path: DatabasePath, inventory, order_id: str) -> bool:
    try:
        with get_connection(database_path) as connection:
            connection.execute(
                "UPDATE order_sagas SET state = 'COMPENSATING' WHERE order_id = ?",
                (order_id,),
            )
            row = connection.execute(
                "SELECT items FROM order_sagas WHERE order_id = ?", (order_id,)
            ).fetchone()
        await inventory.release(json.loads(row["items"]), order_id)
        finish(database_path, order_id, "COMPENSATED")
        return True
    except Exception:
        logger.exception("Compensation of order %s failed, will retry", order_id)
        return False


async def recover(database_path: DatabasePath, inventory, min_age_seconds: int = 30) -> None:
    """Compensate sagas left unfinished (crash, Inventory unreachable)."""
    with get_connection(database_path) as connection:
        rows = connection.execute(
            "SELECT order_id FROM order_sagas "
            "WHERE state IN ('STARTED', 'COMPENSATING') "
            "AND created_at <= datetime('now', ?)",
            (f"-{min_age_seconds} seconds",),
        ).fetchall()
    for row in rows:
        await compensate(database_path, inventory, row["order_id"])
