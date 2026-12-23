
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


def _apply(quantities: Dict[int, int], sign: int, check) -> None:
    """
    Apply all stock changes atomically.

    Rows are locked in sorted order to reduce deadlock risk
    when concurrent transactions update multiple products.
    """
    with database.get_connection() as conn:
        with conn.transaction():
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


def reserve(quantities: Dict[int, int]) -> None:
    """Atomically reserve all requested quantities."""
    def check(product_id, requested, stock):
        if stock is None or stock < requested:
            raise InsufficientStock(
                f"Insufficient stock for product {product_id}"
            )

    _apply(quantities, -1, check)


def release(quantities: Dict[int, int]) -> None:
    """Atomically release all requested quantities."""
    def check(product_id, _quantity, stock):
        if stock is None:
            raise ProductNotFound(
                f"Product {product_id} not found"
            )

    _apply(quantities, +1, check)
