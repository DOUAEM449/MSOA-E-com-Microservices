
"""Stock business rules shared by REST and gRPC interfaces."""

from typing import Dict, Iterable, Optional, Tuple

import database


class StockError(Exception):
    """Base class for stock-related business errors."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ProductNotFound(StockError):
    pass


class InsufficientStock(StockError):
    pass


class ReservationReleased(StockError):
    pass


def aggregate(pairs: Iterable[Tuple[int, int]]) -> Dict[int, int]:
    """Sum quantities of duplicate product lines."""
    quantities: Dict[int, int] = {}

    for product_id, quantity in pairs:
        quantities[product_id] = (
            quantities.get(product_id, 0) + quantity
        )

    return quantities


def _stock_of(conn, product_id: int) -> Optional[int]:
    row = conn.execute(
        """
        SELECT quantity
        FROM stock
        WHERE product_id = %s
        """,
        (product_id,),
    ).fetchone()

    return None if row is None else row["quantity"]


def get_stock(product_id: int) -> int:
    """Return current stock or raise ProductNotFound."""
    with database.get_connection() as conn:
        stock = _stock_of(conn, product_id)

    if stock is None:
        raise ProductNotFound(f"Product {product_id} not found")

    return stock


def is_available(quantities: Dict[int, int]) -> bool:
    """Return True if every requested product is available."""
    with database.get_connection() as conn:
        for product_id, requested in quantities.items():
            stock = _stock_of(conn, product_id)

            if stock is None or stock < requested:
                return False

    return True


def _apply(conn, quantities: Dict[int, int], sign: int, check) -> None:
    """
    Apply all stock changes atomically.

    Rows are locked in sorted order to reduce deadlock risk
    when concurrent transactions update multiple products.
    """
    stocks = {}

    # Lock all requested product rows in a stable order.
    for product_id in sorted(quantities):
        row = conn.execute(
            """
            SELECT quantity
            FROM stock
            WHERE product_id = %s
            FOR UPDATE
            """,
            (product_id,),
        ).fetchone()

        stocks[product_id] = (
            None if row is None else row["quantity"]
        )

    # Validate every product before changing any stock.
    for product_id, quantity in quantities.items():
        check(
            product_id,
            quantity,
            stocks[product_id],
        )

    # Apply changes only after all validations pass.
    for product_id, quantity in quantities.items():
        conn.execute(
            """
            UPDATE stock
            SET quantity = quantity + %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE product_id = %s
            """,
            (sign * quantity, product_id),
        )


def reserve(quantities: Dict[int, int], order_id: str = "") -> None:
    """Atomically reserve all quantities. With an order_id, a retry does nothing."""
    def check(product_id, requested, stock):
        if stock is None or stock < requested:
            raise InsufficientStock(
                f"Insufficient stock for product {product_id}"
            )

    with database.get_connection() as conn:
        if order_id:
            created = conn.execute(
                "INSERT INTO inventory_reservations (order_id, status) "
                "VALUES (%s, 'RESERVED') ON CONFLICT DO NOTHING RETURNING order_id",
                (order_id,),
            ).fetchone()
            if created is None:
                row = conn.execute(
                    "SELECT status FROM inventory_reservations WHERE order_id = %s",
                    (order_id,),
                ).fetchone()
                if row["status"] == "RELEASED":
                    raise ReservationReleased(
                        f"Reservation for order {order_id} was already released"
                    )
                return

        _apply(conn, quantities, -1, check)

        if order_id:
            for product_id, quantity in quantities.items():
                conn.execute(
                    "INSERT INTO inventory_reservation_items "
                    "(order_id, product_id, quantity) VALUES (%s, %s, %s)",
                    (order_id, product_id, quantity),
                )


def release(quantities: Dict[int, int], order_id: str = "") -> None:
    """Give stock back. With an order_id, only what that order reserved, once."""
    def check(product_id, _quantity, stock):
        if stock is None:
            raise ProductNotFound(
                f"Product {product_id} not found"
            )

    with database.get_connection() as conn:
        if order_id:
            # If nothing was reserved yet, leave a RELEASED mark so that a
            # late reserve request for this order is refused.
            marked = conn.execute(
                "INSERT INTO inventory_reservations (order_id, status) "
                "VALUES (%s, 'RELEASED') ON CONFLICT DO NOTHING RETURNING order_id",
                (order_id,),
            ).fetchone()
            if marked is not None:
                return
            changed = conn.execute(
                "UPDATE inventory_reservations SET status = 'RELEASED', "
                "updated_at = CURRENT_TIMESTAMP "
                "WHERE order_id = %s AND status = 'RESERVED' RETURNING order_id",
                (order_id,),
            ).fetchone()
            if changed is None:
                return
            rows = conn.execute(
                "SELECT product_id, quantity FROM inventory_reservation_items "
                "WHERE order_id = %s",
                (order_id,),
            ).fetchall()
            quantities = {r["product_id"]: r["quantity"] for r in rows}

        _apply(conn, quantities, +1, check)


def list_stock() -> list:
    with database.get_connection() as conn:
        rows = conn.execute(
            "SELECT product_id, quantity FROM stock ORDER BY product_id"
        ).fetchall()
    return [{"productId": r["product_id"], "stock": r["quantity"]} for r in rows]


def set_quantity(product_id: int, quantity: int) -> None:
    """Replace the quantity of an existing product."""
    with database.get_connection() as conn:
        row = conn.execute(
            "UPDATE stock SET quantity = %s, updated_at = CURRENT_TIMESTAMP "
            "WHERE product_id = %s RETURNING product_id",
            (quantity, product_id),
        ).fetchone()
    if row is None:
        raise ProductNotFound(f"Product {product_id} not found")
