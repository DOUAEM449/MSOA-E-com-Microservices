"""Lab 8 - Q7: copy the Orders data from the SQLite file to PostgreSQL.

    python migrate_sqlite_to_postgres.py [path/to/orders.db]

The target is ORDERS_DATABASE_URL. The SQLite file is opened read-only. Everything
runs in one transaction, and rows already in PostgreSQL are left untouched, so the
script can be run again safely.
"""

import sqlite3
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from database import DATABASE_URL, create_pool, initialize_database


def read_sqlite(path: Path):
    source = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        orders = source.execute(
            "SELECT id, user_id, customer_name, customer_address, customer_city,"
            " total, status, created_at FROM orders"
        ).fetchall()
        items = source.execute(
            "SELECT id, order_id, product_id, name, price, quantity"
            " FROM order_items ORDER BY id"
        ).fetchall()
    finally:
        source.close()
    # REAL -> NUMERIC and ISO text -> TIMESTAMPTZ
    orders = [
        (*o[:5], Decimal(str(o[5])), o[6], datetime.fromisoformat(o[7])) for o in orders
    ]
    items = [(*i[:4], Decimal(str(i[4])), i[5]) for i in items]
    return orders, items


def migrate(path: Path, database_url: str = DATABASE_URL) -> None:
    orders, items = read_sqlite(path)
    items_by_order = {}
    for item in items:
        items_by_order.setdefault(item[1], []).append(item[1:])

    with create_pool(database_url) as database:
        initialize_database(database)
        with database.connection() as connection, connection.cursor() as cursor:
            added = 0
            for order in orders:
                cursor.execute(
                    "INSERT INTO orders (id, user_id, customer_name, customer_address,"
                    " customer_city, total, status, created_at)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
                    " ON CONFLICT (id) DO NOTHING",
                    order,
                )
                if cursor.rowcount == 0:
                    continue  # already migrated, with its items
                added += 1
                # New item ids: PostgreSQL generates them, in the same order.
                cursor.executemany(
                    "INSERT INTO order_items (order_id, product_id, name, price, quantity)"
                    " VALUES (%s, %s, %s, %s, %s)",
                    items_by_order.get(order[0], []),
                )

            # Check inside the transaction: any difference cancels everything.
            ids = [order[0] for order in orders]
            cursor.execute(
                "SELECT count(*) AS n, coalesce(sum(total), 0) AS total"
                " FROM orders WHERE id = ANY(%s)", (ids,))
            row = cursor.fetchone()
            cursor.execute(
                "SELECT count(*) AS n FROM order_items WHERE order_id = ANY(%s)", (ids,))
            item_count = cursor.fetchone()["n"]
            expected = (len(orders), sum(o[5] for o in orders), len(items))
            actual = (row["n"], row["total"], item_count)
            if actual != expected:
                raise SystemExit(f"Mismatch, nothing saved: SQLite {expected}, PostgreSQL {actual}")
    print(f"SQLite:     {expected[0]} orders, {expected[2]} items, total {expected[1]}")
    print(f"PostgreSQL: {actual[0]} orders, {actual[2]} items, total {actual[1]}")
    print(f"Added now: {added}. Already there: {len(orders) - added}.")


if __name__ == "__main__":
    default = Path(__file__).resolve().parent / "db" / "orders.db"
    migrate(Path(sys.argv[1]) if len(sys.argv) > 1 else default)
