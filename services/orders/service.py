import asyncio
import logging
import math
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple
from uuid import uuid4

import httpx
import psycopg
from fastapi import HTTPException

import outbox
import refunds
import saga
from database import Database
from schemas import CreateOrderInput, OrderStatus

if TYPE_CHECKING:
    from inventory_client import InventoryGateway


logger = logging.getLogger(__name__)

STATUS_TRANSITIONS = {
    OrderStatus.PENDING_PAYMENT: {OrderStatus.PAID},
    OrderStatus.PAID: {OrderStatus.SHIPPED},
    OrderStatus.SHIPPED: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
}
RESERVABLE_STATUSES = {OrderStatus.PENDING_PAYMENT, OrderStatus.PAID}


def _format_timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def _load_order(connection: psycopg.Connection, order_id: str) -> Optional[Dict[str, Any]]:
    order = connection.execute(
        "SELECT * FROM orders WHERE id = %s", (order_id,)
    ).fetchone()
    if order is None:
        return None

    items = connection.execute(
        """
        SELECT product_id, name, price, quantity
        FROM order_items
        WHERE order_id = %s
        ORDER BY id
        """,
        (order_id,),
    ).fetchall()
    return {
        "id": order["id"],
        "userId": order["user_id"],
        "customer": {
            "name": order["customer_name"],
            "address": order["customer_address"],
            "city": order["customer_city"],
        },
        "items": [
            {
                "productId": item["product_id"],
                "name": item["name"],
                "price": float(item["price"]),
                "quantity": item["quantity"],
            }
            for item in items
        ],
        "total": float(order["total"]),
        "status": order["status"],
        "createdAt": _format_timestamp(order["created_at"]),
    }


def get_order(database: Database, order_id: str) -> Dict[str, Any]:
    with database.connection() as connection:
        order = _load_order(connection, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return order


def get_orders(database: Database, user_id: str) -> List[Dict[str, Any]]:
    with database.connection() as connection:
        rows = connection.execute(
            "SELECT id FROM orders WHERE user_id = %s ORDER BY created_at DESC, id",
            (user_id,),
        ).fetchall()
        return [
            order
            for row in rows
            if (order := _load_order(connection, row["id"])) is not None
        ]


def _upstream_message(response: httpx.Response, fallback: str) -> str:
    try:
        body = response.json()
    except ValueError:
        return fallback
    if isinstance(body, dict) and isinstance(body.get("message"), str):
        return body["message"]
    return fallback


def _parse_product(product_id: int, response: httpx.Response) -> Tuple[str, float]:
    if response.status_code == 404:
        raise HTTPException(
            status_code=404,
            detail=f"Product {product_id} was not found in the catalog.",
        )
    if response.is_error:
        logger.warning(
            "Catalog returned HTTP %s while loading product %s",
            response.status_code,
            product_id,
        )
        raise HTTPException(
            status_code=502,
            detail="The catalog service could not provide product information.",
        )
    try:
        product = response.json()
        name = product["name"]
        raw_price = product["price"]
        # Support both Catalog API v1 (numeric price) and v2
        # ({amount, currency}) during an independent microservice migration.
        if isinstance(raw_price, dict):
            raw_price = raw_price["amount"]
        price_decimal = Decimal(str(raw_price))
        price = float(price_decimal)
        if (
            not isinstance(name, str)
            or not name.strip()
            or isinstance(raw_price, bool)
            or not price_decimal.is_finite()
            or price < 0
            or not math.isfinite(price)
        ):
            raise ValueError("Invalid product fields")
    except (KeyError, TypeError, ValueError, InvalidOperation):
        logger.warning("Catalog returned invalid information for product %s", product_id)
        raise HTTPException(
            status_code=502,
            detail="The catalog service returned invalid product information.",
        )
    return name.strip(), price


async def _catalog_products(
    client: httpx.AsyncClient,
    catalog_url: str,
    product_ids: List[int],
) -> Dict[int, Tuple[str, float]]:
    try:
        responses = await asyncio.gather(
            *(
                client.get(f"{catalog_url.rstrip('/')}/products/{product_id}")
                for product_id in product_ids
            )
        )
    except httpx.TimeoutException:
        logger.warning("Catalog request timed out")
        raise HTTPException(
            status_code=504, detail="The catalog service timed out."
        )
    except httpx.RequestError:
        logger.exception("Could not reach catalog service")
        raise HTTPException(
            status_code=503, detail="The catalog service is unavailable."
        )
    return {
        product_id: _parse_product(product_id, response)
        for product_id, response in zip(product_ids, responses)
    }


async def _reserve_inventory(
    client: httpx.AsyncClient, inventory_url: str, items: List[Dict[str, int]],
    order_id: str = "",
) -> None:
    try:
        response = await client.post(
            f"{inventory_url.rstrip('/')}/api/inventory/reserve",
            json={"items": items, "orderId": order_id},
        )
    except httpx.TimeoutException:
        logger.warning("Inventory reservation request timed out")
        raise HTTPException(
            status_code=504,
            detail="The inventory service timed out while reserving stock.",
        )
    except httpx.RequestError:
        logger.exception("Could not reach inventory service")
        raise HTTPException(
            status_code=503,
            detail="The inventory service is unavailable.",
        )
    if response.is_error:
        message = _upstream_message(response, "Inventory reservation failed.")
        status_code = 409 if response.status_code == 409 else 502
        raise HTTPException(status_code=status_code, detail=message)


async def _release_inventory(
    client: httpx.AsyncClient, inventory_url: str, items: List[Dict[str, int]],
    order_id: str = "",
) -> None:
    try:
        response = await client.post(
            f"{inventory_url.rstrip('/')}/api/inventory/release",
            json={"items": items, "orderId": order_id},
        )
    except httpx.TimeoutException:
        logger.warning("Inventory release request timed out")
        raise HTTPException(
            status_code=504,
            detail="The inventory service timed out while releasing stock.",
        )
    except httpx.RequestError:
        logger.exception("Could not reach inventory service")
        raise HTTPException(
            status_code=503,
            detail="The inventory service is unavailable.",
        )
    if response.is_error:
        message = _upstream_message(response, "Inventory release failed.")
        status_code = 409 if response.status_code == 409 else 502
        raise HTTPException(status_code=status_code, detail=message)


async def create_order(
    database: Database,
    client: httpx.AsyncClient,
    catalog_url: str,
    inventory: "InventoryGateway",
    payload: CreateOrderInput,
) -> Dict[str, Any]:
    quantities: Dict[int, int] = {}
    for item in payload.items:
        quantities[item.product_id] = (
            quantities.get(item.product_id, 0) + item.quantity
        )
        if quantities[item.product_id] > 10000:
            raise HTTPException(
                status_code=400,
                detail="Combined quantity for a product cannot exceed 10000.",
            )

    product_ids = list(quantities)
    products = await _catalog_products(client, catalog_url, product_ids)
    order_items = [
        {
            "productId": product_id,
            "name": products[product_id][0],
            "price": products[product_id][1],
            "quantity": quantities[product_id],
        }
        for product_id in product_ids
    ]
    inventory_items = [
        {"productId": item["productId"], "quantity": item["quantity"]}
        for item in order_items
    ]
    total_decimal = sum(
        (
            Decimal(str(item["price"])) * item["quantity"]
            for item in order_items
        ),
        Decimal("0"),
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total = float(total_decimal)
    if not math.isfinite(total):
        raise HTTPException(status_code=400, detail="Order total is invalid.")

    await inventory.ensure_available(inventory_items)

    # Saga (orchestration), see saga.py
    order_id = str(uuid4())
    saga.start(database, order_id, inventory_items)
    try:
        await inventory.reserve(inventory_items, order_id)
    except HTTPException as error:
        if error.status_code < 500:
            saga.compensated(database, order_id)  # refused: nothing was reserved
        else:
            # No clear answer (timeout, crash): the stock may be reserved.
            await saga.compensate(database, inventory, order_id)
        raise

    created_at = datetime.now(timezone.utc)
    try:
        with database.connection() as connection:
            connection.execute(
                """
                INSERT INTO orders (
                    id, user_id, customer_name, customer_address,
                    customer_city, total, status, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    order_id,
                    payload.user_id,
                    payload.customer.name,
                    payload.customer.address,
                    payload.customer.city,
                    total_decimal,
                    OrderStatus.PENDING_PAYMENT.value,
                    created_at,
                ),
            )
            connection.cursor().executemany(
                """
                INSERT INTO order_items (order_id, product_id, name, price, quantity)
                VALUES (%s, %s, %s, %s, %s)
                """,
                [
                    (
                        order_id,
                        item["productId"],
                        item["name"],
                        Decimal(str(item["price"])),
                        item["quantity"],
                    )
                    for item in order_items
                ],
            )
            saga.complete(connection, order_id)
            outbox.add_event(
                connection,
                "OrderCreated",
                order_id,
                {
                    "userId": payload.user_id,
                    "total": total,
                    "itemsCount": len(order_items),
                    "items": [
                        {
                            "productId": item["productId"],
                            "quantity": item["quantity"],
                            "price": item["price"],
                        }
                        for item in order_items
                    ],
                },
            )
    except (psycopg.Error, saga.SagaAborted):
        logger.exception("Could not persist order %s", order_id)
        if not await saga.compensate(database, inventory, order_id):
            raise HTTPException(
                status_code=500,
                detail=(
                    "Order creation failed. The reserved stock will be released "
                    "automatically."
                ),
            )
        raise HTTPException(
            status_code=500,
            detail="Order could not be saved. Reserved stock was released.",
        )

    return get_order(database, order_id)


def _load_order_and_status(
    connection: psycopg.Connection, order_id: str
) -> Tuple[Dict[str, Any], OrderStatus]:
    # FOR UPDATE locks this order until the transaction ends: two replicas cannot
    # change the same order at the same time. Other orders are not blocked.
    row = connection.execute(
        "SELECT status FROM orders WHERE id = %s FOR UPDATE", (order_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    try:
        status = OrderStatus(row["status"])
    except ValueError:
        logger.error("Order %s has an unsupported status %r", order_id, row["status"])
        raise HTTPException(
            status_code=409, detail="Order has an unsupported current status."
        )
    order = _load_order(connection, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return order, status


async def update_order_status(
    database: Database,
    inventory: "InventoryGateway",
    order_id: str,
    new_status: OrderStatus,
) -> Dict[str, Any]:
    if new_status == OrderStatus.CANCELLED:
        return await cancel_order(database, inventory, order_id)

    with database.connection() as connection:
        _, current_status = _load_order_and_status(connection, order_id)
        # Same status again is accepted without change (idempotent): Shipping sets
        # SHIPPED/DELIVERED, then the frontend tracker sends the same status.
        if new_status != current_status:
            if new_status not in STATUS_TRANSITIONS[current_status]:
                raise HTTPException(
                    status_code=409,
                    detail=f"Invalid status transition: {current_status.value} to {new_status.value}.",
                )
            connection.execute(
                "UPDATE orders SET status = %s WHERE id = %s",
                (new_status.value, order_id),
            )
            outbox.add_event(
                connection,
                "OrderStatusChanged",
                order_id,
                {"from": current_status.value, "to": new_status.value},
            )
    return get_order(database, order_id)


async def cancel_order(
    database: Database,
    inventory: "InventoryGateway",
    order_id: str,
) -> Dict[str, Any]:
    with database.connection() as connection:
        order, current_status = _load_order_and_status(connection, order_id)
        if current_status not in RESERVABLE_STATUSES:
            raise HTTPException(
                status_code=409,
                detail="This order cannot be cancelled in its current status.",
            )
        previous_status = current_status.value
        connection.execute(
            "UPDATE orders SET status = %s WHERE id = %s",
            (OrderStatus.CANCELLED.value, order_id),
        )
        has_saga = saga.begin_cancellation(connection, order_id, previous_status)

    items = [
        {"productId": item["productId"], "quantity": item["quantity"]}
        for item in order["items"]
    ]
    try:
        await inventory.release(items, order_id if has_saga else "")
    except HTTPException:
        try:
            with database.connection() as connection:
                connection.execute(
                    "UPDATE orders SET status = %s WHERE id = %s AND status = %s",
                    (previous_status, order_id, OrderStatus.CANCELLED.value),
                )
                saga.undo_cancellation(connection, order_id)
        except psycopg.Error:
            logger.exception("Could not restore status for cancelled order %s", order_id)
            raise HTTPException(
                status_code=500,
                detail=(
                    "Inventory release failed and the order status could not be "
                    "restored. Contact support."
                ),
            )
        raise
    if has_saga:
        saga.compensated(database, order_id)  # also records the event
    else:
        with database.connection() as connection:
            outbox.add_event(
                connection,
                "OrderStatusChanged",
                order_id,
                {"from": previous_status, "to": OrderStatus.CANCELLED.value},
            )
            refunds.request(connection, order_id)
    return get_order(database, order_id)
