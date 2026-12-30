"""Publishes the rows of stock_outbox to Kafka (at least once)."""
import json
import logging
import os
import threading

from confluent_kafka import Producer

import database

logger = logging.getLogger("uvicorn.error")


def to_event(row):
    return {
        "eventId": f"inventory-{row['id']}",
        "eventType": "StockChanged",
        "source": "inventory",
        "occurredAt": row["occurred_at"].isoformat(),
        "orderId": "",
        "data": {
            "productId": row["product_id"],
            "quantity": row["quantity"],
            "operation": row["operation"],
            "version": row["id"],
        },
    }


def publish_pending(producer, topic):
    """Send pending rows; delete only those Kafka confirmed."""
    with database.get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM stock_outbox ORDER BY id LIMIT 100 FOR UPDATE SKIP LOCKED"
        ).fetchall()
        delivered = []
        for row in rows:
            def done(error, _message, row_id=row["id"]):
                if error is None:
                    delivered.append(row_id)

            producer.produce(
                topic,
                key=f"product-{row['product_id']}",
                value=json.dumps(to_event(row)),
                on_delivery=done,
            )
        producer.flush(10)
        if delivered:
            conn.execute("DELETE FROM stock_outbox WHERE id = ANY(%s)", (delivered,))
    return len(delivered)


def start():
    """Start the relay thread. Without Kafka settings, events wait in the table."""
    servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS")
    if not servers:
        return None
    stop = threading.Event()

    def run():
        producer = Producer({"bootstrap.servers": servers, "message.timeout.ms": 5000})
        topic = os.getenv("KAFKA_TOPIC", "ecommerce-events")
        while not stop.is_set():
            try:
                publish_pending(producer, topic)
            except Exception:
                logger.exception("Stock events not published, will retry")
            stop.wait(1)

    threading.Thread(target=run, daemon=True, name="stock-outbox").start()
    return stop
