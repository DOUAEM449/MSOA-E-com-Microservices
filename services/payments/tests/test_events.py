"""Lab 8 (Q13) - Outbox: events are saved with the payment, then sent to Kafka."""

import json
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

import events
from database import open_pool

TOPIC = "ecommerce-events"
DATA = {"paymentId": "payment-1", "amount": 100.5, "method": "CARD"}


class FakeProducer:
    """Kafka stand-in: confirms every message, or none while it is down."""

    def __init__(self, down: bool = False, latency: float = 0) -> None:
        self.down = down
        self.latency = latency
        self.sent = []
        self._waiting = []

    def produce(self, topic, key, value, on_delivery):
        self._waiting.append((topic, key, json.loads(value), on_delivery))

    def flush(self, _timeout):
        time.sleep(self.latency)
        for topic, key, event, on_delivery in self._waiting:
            if self.down:
                on_delivery("broker unreachable", None)
            else:
                self.sent.append((topic, key, event))
                on_delivery(None, None)
        self._waiting = []


@pytest.fixture
def pool(db_url):
    pool = open_pool(db_url)
    yield pool
    pool.close()


def record(pool, event_type="PaymentCompleted", order_id="order-1"):
    with pool.connection() as conn:
        events.record_event(conn, event_type, order_id, DATA)


def waiting(pool) -> list:
    with pool.connection() as conn:
        rows = conn.execute("SELECT event FROM payments_outbox ORDER BY id").fetchall()
    return [row["event"] for row in rows]


def test_event_uses_the_team_envelope(pool):
    record(pool)
    [event] = waiting(pool)
    assert set(event) == {
        "eventId", "eventType", "source", "occurredAt", "orderId", "data",
    }
    assert event["eventType"] == "PaymentCompleted"
    assert event["source"] == "payments"
    assert event["orderId"] == "order-1"
    assert event["data"] == DATA
    assert event["occurredAt"].endswith("Z")


def test_rolled_back_transaction_leaves_no_event(pool):
    with pytest.raises(RuntimeError):
        with pool.connection() as conn:
            events.record_event(conn, "PaymentCompleted", "order-1", DATA)
            raise RuntimeError("the payment could not be saved")
    assert waiting(pool) == []


def test_events_are_sent_in_order_then_deleted(pool):
    record(pool, "PaymentCompleted")
    record(pool, "PaymentRefunded")
    producer = FakeProducer()

    assert events.publish_pending(pool, producer, TOPIC) == 2
    assert [(topic, key, event["eventType"]) for topic, key, event in producer.sent] == [
        (TOPIC, "order-1", "PaymentCompleted"),
        (TOPIC, "order-1", "PaymentRefunded"),
    ]
    assert waiting(pool) == []
    assert events.publish_pending(pool, producer, TOPIC) == 0


def test_event_waits_while_kafka_is_down(pool):
    record(pool)
    [event] = waiting(pool)
    producer = FakeProducer(down=True)

    assert events.publish_pending(pool, producer, TOPIC) == 0
    assert waiting(pool) == [event]

    producer.down = False
    assert events.publish_pending(pool, producer, TOPIC) == 1
    assert producer.sent == [(TOPIC, "order-1", event)]  # same eventId
    assert waiting(pool) == []


def test_two_replicas_send_each_event_once(pool):
    for number in range(20):
        record(pool, order_id=f"order-{number}")
    producers = [FakeProducer(latency=0.2) for _ in range(4)]
    with ThreadPoolExecutor(4) as replicas:
        counts = list(
            replicas.map(lambda p: events.publish_pending(pool, p, TOPIC), producers)
        )
    assert sorted(counts) == [0, 0, 0, 20]
    assert waiting(pool) == []


def test_relay_survives_an_error_and_stops(pool, monkeypatch):
    calls = []

    def publish(*_args):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database unavailable")

    monkeypatch.setattr(events, "Producer", lambda _config: FakeProducer())
    monkeypatch.setattr(events, "publish_pending", publish)
    monkeypatch.setattr(events, "RELAY_INTERVAL_SECONDS", 0.01)

    relay = events.OutboxRelay(pool)
    relay.start()
    deadline = time.monotonic() + 5
    while len(calls) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    relay.stop()
    assert len(calls) >= 2
