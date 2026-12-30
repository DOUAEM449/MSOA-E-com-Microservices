"""Read Model of the dashboard (CQRS query side). Written only from Kafka events."""
import os

import psycopg
from psycopg.rows import dict_row

SCHEMA = """
CREATE TABLE IF NOT EXISTS processed_events (event_id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS product_stock (
    product_id INTEGER PRIMARY KEY, quantity INTEGER, version BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS order_view (
    order_id TEXT PRIMARY KEY, status TEXT NOT NULL,
    total NUMERIC(12,2), paid_amount NUMERIC(12,2), shipment_status TEXT);
"""
RANK = {"PENDING_PAYMENT": 0, "PAID": 1, "SHIPPED": 2, "DELIVERED": 3, "CANCELLED": 4}


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def initialize():
    with connect() as conn:
        conn.execute(SCHEMA)


def _order_status(conn, order_id, status):
    """Create the order line or move it forward, never backwards."""
    conn.execute(
        "INSERT INTO order_view (order_id, status) VALUES (%s, %s) "
        "ON CONFLICT DO NOTHING", (order_id, status))
    row = conn.execute(
        "SELECT status FROM order_view WHERE order_id = %s", (order_id,)).fetchone()
    if RANK[status] > RANK[row["status"]]:
        conn.execute(
            "UPDATE order_view SET status = %s WHERE order_id = %s", (status, order_id))


def apply(event):
    """Apply one event once. The same event received twice changes nothing."""
    kind, data, order_id = event["eventType"], event["data"], event["orderId"]
    with connect() as conn:
        new = conn.execute(
            "INSERT INTO processed_events VALUES (%s) ON CONFLICT DO NOTHING "
            "RETURNING event_id", (event["eventId"],)).fetchone()
        if new is None:
            return
        if kind == "StockChanged":
            # quantity is NULL when the product was deleted
            conn.execute(
                "INSERT INTO product_stock VALUES (%s, %s, %s) "
                "ON CONFLICT (product_id) DO UPDATE SET "
                "quantity = EXCLUDED.quantity, version = EXCLUDED.version "
                "WHERE product_stock.version < EXCLUDED.version",
                (data["productId"], data["quantity"], data["version"]))
        elif kind == "OrderCreated":
            _order_status(conn, order_id, "PENDING_PAYMENT")
            conn.execute("UPDATE order_view SET total = %s WHERE order_id = %s",
                         (data["total"], order_id))
        elif kind == "OrderStatusChanged":
            _order_status(conn, order_id, data["to"])
        elif kind == "PaymentCompleted":
            _order_status(conn, order_id, "PAID")
            conn.execute("UPDATE order_view SET paid_amount = %s WHERE order_id = %s",
                         (data["amount"], order_id))
        elif kind == "ShipmentCreated":
            # A new shipment is always PREPARING. The order line may not exist yet:
            # events of different services can arrive in another order.
            _order_status(conn, order_id, "PENDING_PAYMENT")
            conn.execute("UPDATE order_view SET shipment_status = "
                         "COALESCE(shipment_status, 'PREPARING') WHERE order_id = %s",
                         (order_id,))
        elif kind == "ShipmentStatusChanged":
            _order_status(conn, order_id, "PENDING_PAYMENT")
            conn.execute("UPDATE order_view SET shipment_status = %s WHERE order_id = %s",
                         (data["to"], order_id))


def dashboard():
    with connect() as conn:
        stock = conn.execute(
            'SELECT product_id AS "productId", quantity FROM product_stock '
            "WHERE quantity IS NOT NULL ORDER BY product_id").fetchall()
        by_status = conn.execute(
            "SELECT status, COUNT(*) AS total FROM order_view GROUP BY status").fetchall()
        money = conn.execute(
            "SELECT COALESCE(SUM(paid_amount) FILTER (WHERE status <> 'CANCELLED'), 0) "
            "AS revenue FROM order_view").fetchone()
        shipments = conn.execute(
            "SELECT shipment_status AS status, COUNT(*) AS total FROM order_view "
            "WHERE shipment_status IS NOT NULL GROUP BY shipment_status").fetchall()
    return {
        "stock": stock,
        "lowStock": [p["productId"] for p in stock if p["quantity"] < 10],
        "ordersByStatus": {r["status"]: r["total"] for r in by_status},
        "revenue": float(money["revenue"]),
        "shipmentsByStatus": {r["status"]: r["total"] for r in shipments},
    }
