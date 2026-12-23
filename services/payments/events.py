"""
Kafka events of the Payments service.

Lab 8 (Q13) - Transactional outbox. The transaction that changes a payment also
writes its event in payments_outbox: both are saved, or neither. A thread then
sends the event to Kafka and deletes the row once Kafka has confirmed it, so no
event is lost when Kafka or the service stops.

An event can be sent twice (crash between the confirmation and the delete). It
keeps its eventId, and the consumers ignore an eventId they already know.
"""

import json
import logging
import os
import threading
from datetime import datetime, timezone
from uuid import uuid4

from confluent_kafka import Producer
from psycopg.types.json import Jsonb

logger = logging.getLogger(__name__)

RELAY_INTERVAL_SECONDS = 1
BATCH_SIZE = 100


def record_event(conn, event_type: str, order_id: str, data: dict) -> None:
    """Write an event in the current transaction (envelope: docs/LAB4_CONTRACTS.md §3)."""
    event = {
        "eventId": str(uuid4()),
        "eventType": event_type,
        "source": "payments",
        "occurredAt": datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z"),
        "orderId": order_id,
        "data": data,
    }
    conn.execute("INSERT INTO payments_outbox (event) VALUES (%s)", (Jsonb(event),))


def publish_pending(pool, producer, topic: str) -> int:
    """
    Send the waiting events, oldest first, and delete those Kafka has confirmed.

    FOR UPDATE makes the other replicas wait, so the events of one order are
    never sent in the wrong order. Returns the number of confirmed events.
    """
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT id, event FROM payments_outbox ORDER BY id LIMIT %s FOR UPDATE",
            (BATCH_SIZE,),
        ).fetchall()
        if not rows:
            return 0

        confirmed = []
        for row in rows:

            def on_delivery(error, _message, row_id=row["id"]):
                if error is None:
                    confirmed.append(row_id)
                else:
                    logger.warning("Kafka delivery failed, will retry: %s", error)

            producer.produce(
                topic=topic,
                key=row["event"]["orderId"],
                value=json.dumps(row["event"], ensure_ascii=False),
                on_delivery=on_delivery,
            )
        producer.flush(6)  # a little more than message.timeout.ms
        conn.execute("DELETE FROM payments_outbox WHERE id = ANY(%s)", (confirmed,))
    if confirmed:
        logger.info("%d event(s) confirmed by Kafka", len(confirmed))
    return len(confirmed)


class OutboxRelay:
    """Background thread that empties payments_outbox. Every replica runs one."""

    def __init__(self, pool) -> None:
        self._pool = pool
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="payments-outbox", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Events that are still waiting stay in the table for the next start."""
        self._stop.set()
        self._thread.join()

    def _run(self) -> None:
        producer = Producer(
            {
                "bootstrap.servers": os.getenv(
                    "KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"
                ),
                "enable.idempotence": True,  # keeps the order when a send is retried
                "message.timeout.ms": 5000,
            }
        )
        topic = os.getenv("KAFKA_TOPIC", "ecommerce-events")
        while not self._stop.is_set():
            try:
                publish_pending(self._pool, producer, topic)
            except Exception as exc:
                logger.warning("Events not published, will retry: %s", exc)
            self._stop.wait(RELAY_INTERVAL_SECONDS)
