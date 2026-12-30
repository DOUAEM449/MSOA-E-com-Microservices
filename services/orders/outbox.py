"""Transactional outbox: Orders events reach Kafka even if Kafka is down (Lab 8).

add_event() writes the event in the SAME transaction as the order change, so both
are saved or neither. A background thread then sends the rows to Kafka and deletes
only those Kafka confirmed. An event can arrive twice (same eventId), never zero times.
"""

import json
import logging
import os
import threading
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
from confluent_kafka import Producer
from psycopg.types.json import Jsonb

from database import Database

logger = logging.getLogger(__name__)


def add_event(connection: psycopg.Connection, event_type: str, order_id: str, data: dict) -> None:
    event = {
        "eventId": str(uuid4()),
        "eventType": event_type,
        "source": "orders",
        "occurredAt": datetime.now(timezone.utc).isoformat(
            timespec="milliseconds"
        ).replace("+00:00", "Z"),
        "orderId": order_id,
        "data": data,
    }
    connection.execute("INSERT INTO order_outbox (event) VALUES (%s)", (Jsonb(event),))


def publish_pending(database: Database, producer: Producer, topic: str) -> bool:
    """Send up to 100 waiting events. Return False if some were not confirmed."""
    with database.connection() as connection:
        # One replica publishes at a time, which keeps the events in order.
        locked = connection.execute(
            "SELECT pg_try_advisory_xact_lock(hashtext('orders-outbox')) AS ok"
        ).fetchone()["ok"]
        if not locked:
            return True
        rows = connection.execute(
            "SELECT id, event FROM order_outbox ORDER BY id LIMIT 100"
        ).fetchall()
        delivered = []
        for row in rows:
            def on_delivery(error, _message, row_id=row["id"]):
                if error is None:
                    delivered.append(row_id)

            producer.produce(
                topic,
                key=row["event"]["orderId"],  # same order -> same partition -> in order
                value=json.dumps(row["event"], ensure_ascii=False),
                on_delivery=on_delivery,
            )
        producer.flush(10)
        if delivered:
            connection.execute("DELETE FROM order_outbox WHERE id = ANY(%s)", (delivered,))
    return len(delivered) == len(rows)


class OutboxRelay:
    """Background thread. KAFKA_BOOTSTRAP_SERVERS="" disables it: events then wait."""

    def __init__(self, database: Database):
        self._database = database
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="outbox")

    def start(self) -> None:
        if os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"):
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=15)

    def _run(self) -> None:
        producer = Producer({
            "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
            "message.timeout.ms": 5000,
            "enable.idempotence": True,
        })
        topic = os.getenv("KAFKA_TOPIC", "ecommerce-events")
        while not self._stop.is_set():
            try:
                published = publish_pending(self._database, producer, topic)
                if not published:
                    logger.warning("Kafka did not confirm all events, will retry")
            except Exception:
                published = False
                logger.exception("Outbox not published, will retry")
            self._stop.wait(0.5 if published else 5)
