"""
Business rules of the Payments service.

Lab 8 - Payments takes part in the "place an order" saga:

    local transaction    PENDING -> SUCCESS      when Orders has marked the order PAID
    abandoned            PENDING -> (deleted)    when Orders refused: nothing was paid
    compensation         SUCCESS -> REFUNDED     when the order has been cancelled

A payment is written as PENDING *before* Orders is called. If the answer of
Orders is lost (timeout, crash), the row remains and settle_stale_payments()
finds out later what really happened, instead of deleting a payment whose order
is PAID.
"""

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional, Tuple

import httpx
from psycopg.errors import UniqueViolation
from psycopg_pool import ConnectionPool

from events import record_event
from messaging import ShipmentRequestPublisher, build_shipment_requested

logger = logging.getLogger(__name__)

# A payment still PENDING after this delay has lost its request (one request
# lasts at most about 12 s: two calls to Orders with 5 s timeouts).
STALE_AFTER_SECONDS = 30

PAID_STATUSES = {"PAID", "SHIPPED", "DELIVERED"}

Error = Tuple[int, dict]


def _row_to_dict(row: dict) -> dict:
    """Convert a database row to the JSON object of the API."""
    return {
        "id": row["id"],
        "orderId": row["order_id"],
        "amount": float(row["amount"]),
        "method": row["method"],
        "status": row["status"],
        "createdAt": row["created_at"]
        .astimezone(timezone.utc)
        .strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


# -- Reads -------------------------------------------------------------------


def list_payments(pool: ConnectionPool) -> list:
    """Return all payments, newest first."""
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM payments ORDER BY created_at DESC, id"
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def get_payment_and_owner(
    pool: ConnectionPool, order_id: str
) -> Tuple[Optional[dict], Optional[str]]:
    """
    Return the payment of an order and the id of the customer who paid it.

    The owner is None for a payment made before Lab 9: it was not recorded.
    """
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT * FROM payments WHERE order_id = %s", (order_id,)
        ).fetchone()
    return (_row_to_dict(row), row["user_id"]) if row else (None, None)


def get_payment_by_order(pool: ConnectionPool, order_id: str) -> Optional[dict]:
    """Return the payment for a given order, or None."""
    return get_payment_and_owner(pool, order_id)[0]


# -- Writes: one function = one local transaction ----------------------------
#
# The Kafka event is written by the same transaction (outbox, see events.py).


def _insert_pending(
    pool: ConnectionPool, order_id: str, total: float, method: str, user_id: str
) -> Optional[dict]:
    """Insert a PENDING payment, or return None if the order already has one."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    try:
        with pool.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO payments
                    (id, order_id, amount, method, status, created_at, user_id)
                VALUES (%s, %s, %s, %s, 'PENDING', %s, %s)
                RETURNING *
                """,
                (
                    f"payment-{uuid.uuid4().hex[:8]}",
                    order_id,
                    Decimal(str(total)),
                    method,
                    now,
                    user_id,
                ),
            ).fetchone()
    except UniqueViolation:
        return None
    return _row_to_dict(row)


def _change_status(
    pool: ConnectionPool, payment_id: str, current: str, new: str, event_type: str
) -> Optional[dict]:
    """Move a payment from one status to another. None if it was not in `current`."""
    with pool.connection() as conn:
        row = conn.execute(
            """
            UPDATE payments SET status = %s, updated_at = now()
            WHERE id = %s AND status = %s
            RETURNING *
            """,
            (new, payment_id, current),
        ).fetchone()
        if row is None:
            return None
        payment = _row_to_dict(row)
        record_event(conn, event_type, payment["orderId"], _event_data(payment))
    return payment


def _delete_pending(pool: ConnectionPool, payment: dict, reason: str) -> bool:
    """Delete a payment that never succeeded, so that the customer can try again."""
    with pool.connection() as conn:
        cursor = conn.execute(
            "DELETE FROM payments WHERE id = %s AND status = 'PENDING'",
            (payment["id"],),
        )
        if cursor.rowcount == 0:
            return False
        record_event(
            conn,
            "PaymentFailed",
            payment["orderId"],
            {**_event_data(payment), "reason": reason},
        )
    return True


def _claim_stale(pool: ConnectionPool, older_than: float) -> List[dict]:
    """
    Take the payments left PENDING for too long.

    Renewing updated_at reserves them: another replica running the same UPDATE
    waits for this one, then no longer sees them as stale.
    """
    with pool.connection() as conn:
        rows = conn.execute(
            """
            UPDATE payments SET updated_at = now()
            WHERE status = 'PENDING'
              AND updated_at <= now() - make_interval(secs => %s)
            RETURNING *
            """,
            (older_than,),
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


# -- Calls to Orders ---------------------------------------------------------


async def _fetch_order(
    http_client: httpx.AsyncClient, orders_url: str, order_id: str
) -> Tuple[Optional[dict], Optional[Error]]:
    try:
        resp = await http_client.get(f"{orders_url}/api/orders/{order_id}")
    except httpx.TransportError:
        return None, (503, {"message": "Orders service is unavailable"})

    if resp.status_code == 404:
        return None, (404, {"message": f"Order {order_id} not found"})
    if resp.status_code != 200:
        return None, (502, {"message": "Unexpected response from Orders service"})
    return resp.json(), None


async def _mark_order_paid(
    http_client: httpx.AsyncClient,
    orders_url: str,
    order_id: str,
    current_status: Optional[str],
) -> Tuple[str, Optional[Error]]:
    """
    PATCH the order to PAID and say what really happened:

    ("paid", None)      the order is paid
    ("refused", error)  the order is not paid, and this request will not pay it
    ("unknown", error)  no answer: the order may or may not be paid
    """
    if current_status in PAID_STATUSES:
        return "paid", None  # a previous request did it, only its answer was lost

    unavailable = (
        503, {"message": "Orders service is unavailable, payment was not recorded"}
    )
    try:
        resp = await http_client.patch(
            f"{orders_url}/api/orders/{order_id}/status", json={"status": "PAID"}
        )
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        return "refused", unavailable  # the request was never sent
    except httpx.TransportError:
        resp = None  # sent, but the answer was lost

    if resp is not None and resp.status_code in (200, 204):
        return "paid", None

    # Orders may have committed before failing: read the order to be sure.
    order, _ = await _fetch_order(http_client, orders_url, order_id)
    status = order.get("status") if order else None
    if status in PAID_STATUSES:
        return "paid", None

    if resp is not None and 400 <= resp.status_code < 500:
        if resp.status_code == 409:
            return "refused", (
                409, {"message": f"Order {order_id} can no longer be paid"}
            )
        return "refused", (
            502,
            {
                "message": "Orders service could not mark the order as PAID, "
                "payment was not recorded"
            },
        )
    if status == "CANCELLED":
        return "refused", (
            409, {"message": f"Order {order_id} can no longer be paid"}
        )
    if resp is not None and status is not None:
        return "refused", (
            502,
            {
                "message": "Orders service could not mark the order as PAID, "
                "payment was not recorded"
            },
        )
    return "unknown", (
        503,
        {
            "message": f"Payment for order {order_id} is being verified, "
            "check its status in a moment"
        },
    )


# -- Saga: local transaction -------------------------------------------------


async def create_payment(
    pool: ConnectionPool,
    http_client: httpx.AsyncClient,
    orders_url: str,
    order_id: str,
    method: str,
    user_id: str,
    shipment_publisher: Optional[ShipmentRequestPublisher] = None,
) -> Tuple[Optional[dict], Optional[Error]]:
    """
    Pay an order.
    1. Read the order from Orders (it must belong to user_id and be PENDING_PAYMENT).
    2. Record the payment as PENDING.
    3. Ask Orders to mark the order PAID, then settle the payment (_settle).
    Returns (payment, None) on success or (None, (http_status, body)) on failure.
    """
    order, error = await _fetch_order(http_client, orders_url, order_id)
    if error:
        return None, error

    # Checked first: the status of an order is not told to another customer.
    if order.get("userId") != user_id:
        return None, (403, {"message": "This order belongs to another customer"})

    if order.get("status") != "PENDING_PAYMENT":
        return None, (
            409,
            {
                "message": (
                    f"Order {order_id} is not pending payment "
                    f"(current: {order.get('status')})"
                )
            },
        )

    # psycopg calls are blocking: worker threads keep the event loop free.
    payment = await asyncio.to_thread(
        _insert_pending, pool, order_id, order["total"], method, user_id
    )
    if payment is None:
        return None, (
            409, {"message": f"Payment already exists for order {order_id}"}
        )
    return await _settle(
        pool, http_client, orders_url, payment, order, shipment_publisher
    )


async def _settle(
    pool: ConnectionPool,
    http_client: httpx.AsyncClient,
    orders_url: str,
    payment: dict,
    order: dict,
    shipment_publisher: Optional[ShipmentRequestPublisher],
) -> Tuple[Optional[dict], Optional[Error]]:
    """Give a PENDING payment its final state."""
    order_id = payment["orderId"]
    result, error = await _mark_order_paid(
        http_client, orders_url, order_id, order.get("status")
    )

    if result == "unknown":
        logger.warning(
            "No answer from Orders for %s: payment %s stays PENDING",
            order_id, payment["id"],
        )
        return None, error

    if result == "refused":
        reason = error[1]["message"]
        if await asyncio.to_thread(_delete_pending, pool, payment, reason):
            logger.warning(
                "Payment %s of order %s abandoned: %s", payment["id"], order_id, reason
            )
        return None, error

    settled = await asyncio.to_thread(
        _change_status, pool, payment["id"], "PENDING", "SUCCESS", "PaymentCompleted"
    )
    if settled is None:
        return None, (
            409, {"message": f"Payment already exists for order {order_id}"}
        )

    if shipment_publisher is not None:
        await _request_shipment(shipment_publisher, order, settled)
    return settled, None


async def settle_stale_payments(
    pool: ConnectionPool,
    http_client: httpx.AsyncClient,
    orders_url: str,
    shipment_publisher: Optional[ShipmentRequestPublisher] = None,
    older_than: float = STALE_AFTER_SECONDS,
) -> int:
    """
    Finish the payments left PENDING by a lost answer or a crash.

    Marking the order PAID is idempotent in Orders, so it can be asked again.
    Returns the number of payments that were examined.
    """
    payments = await asyncio.to_thread(_claim_stale, pool, older_than)
    for payment in payments:
        order, error = await _fetch_order(http_client, orders_url, payment["orderId"])
        if error:
            continue  # still PENDING: examined again later
        await _settle(
            pool, http_client, orders_url, payment, order, shipment_publisher
        )
        logger.info("Examined stale payment %s", payment["id"])
    return len(payments)


# -- Saga: compensating transaction ------------------------------------------


async def refund_payment(
    pool: ConnectionPool,
    http_client: httpx.AsyncClient,
    orders_url: str,
    order_id: str,
) -> Tuple[Optional[dict], Optional[Error]]:
    """
    Refund the payment of a cancelled order. Idempotent: asking again returns
    the refunded payment and publishes nothing.

    The row is kept as REFUNDED: the money did move, the history must show it.
    """
    payment = await asyncio.to_thread(get_payment_by_order, pool, order_id)
    if payment is None:
        return None, (404, {"message": f"No payment found for order {order_id}"})
    if payment["status"] == "REFUNDED":
        return payment, None
    if payment["status"] != "SUCCESS":
        return None, (
            409,
            {
                "message": f"Payment for order {order_id} is {payment['status']}, "
                "it cannot be refunded now"
            },
        )

    # Only Orders can call this (Lab 9), but a bug there must not refund an order
    # that is still being delivered.
    order, error = await _fetch_order(http_client, orders_url, order_id)
    if error:
        return None, error
    if order.get("status") != "CANCELLED":
        return None, (
            409,
            {
                "message": f"Order {order_id} is not cancelled "
                f"(current: {order.get('status')})"
            },
        )

    refunded = await asyncio.to_thread(
        _change_status, pool, payment["id"], "SUCCESS", "REFUNDED", "PaymentRefunded"
    )
    if refunded is None:  # another request refunded it in the meantime
        return await asyncio.to_thread(get_payment_by_order, pool, order_id), None
    return refunded, None


# -- Messages ----------------------------------------------------------------


def _event_data(payment: dict) -> dict:
    return {
        "paymentId": payment["id"],
        "amount": payment["amount"],
        "method": payment["method"],
    }


async def _request_shipment(
    publisher: ShipmentRequestPublisher, order: dict, payment: dict
) -> None:
    """Publish ShipmentRequested. Logs and swallows any failure: the payment is already done."""
    message = build_shipment_requested(order, payment)
    try:
        # pika is blocking: run it in a worker thread so the event loop stays free.
        published = await asyncio.to_thread(publisher.publish, message)
    except Exception:
        logger.exception("Unexpected error while publishing %s", message["messageId"])
        published = False
    if not published:
        logger.warning(
            "ShipmentRequested for order %s was NOT published (RabbitMQ unavailable). "
            "Payment %s is still valid.",
            payment["orderId"], payment["id"],
        )
