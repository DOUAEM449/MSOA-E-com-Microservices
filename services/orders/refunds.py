"""Refund of a cancelled order, asked to Payments (last compensation of the Saga, Lab 9).

The request is written in the same transaction as the end of the cancellation, then sent
until Payments answers: a stopped Payments or a crash of Orders cannot lose it. Payments
is idempotent, so sending it twice (two replicas, lost answer) refunds once.
"""

import logging

import httpx
import psycopg

from database import Database

logger = logging.getLogger(__name__)


def request(connection: psycopg.Connection, order_id: str) -> None:
    connection.execute(
        "INSERT INTO order_refunds (order_id) VALUES (%s) ON CONFLICT DO NOTHING", (order_id,)
    )


async def send_pending(database: Database, client: httpx.AsyncClient, payments_url: str) -> None:
    with database.connection() as connection:
        rows = connection.execute(
            "SELECT order_id FROM order_refunds WHERE state = 'PENDING' AND next_try <= now()"
            " ORDER BY next_try LIMIT 50"
        ).fetchall()
    for row in rows:
        await _send(database, client, payments_url, row["order_id"])


async def _send(database, client, payments_url: str, order_id: str) -> None:
    try:
        response = await client.post(f"{payments_url}/api/payments/order/{order_id}/refund")
        status = response.status_code
    except httpx.HTTPError as error:
        logger.warning("Refund of order %s: Payments unreachable (%s)", order_id, error)
        status = None
    # 404: the order was cancelled before any payment.
    state = {200: "REFUNDED", 404: "NOT_PAID"}.get(status)
    with database.connection() as connection:
        if state:
            connection.execute(
                "UPDATE order_refunds SET state = %s WHERE order_id = %s", (state, order_id)
            )
            logger.info("Refund of order %s: %s", order_id, state)
        else:
            if status:
                logger.warning("Refund of order %s: HTTP %s, will retry", order_id, status)
            connection.execute(  # 5 s, 10 s, 15 s... at most 5 minutes
                "UPDATE order_refunds SET attempts = attempts + 1,"
                " next_try = now() + make_interval(secs => LEAST(5 * (attempts + 1), 300))"
                " WHERE order_id = %s",
                (order_id,),
            )
