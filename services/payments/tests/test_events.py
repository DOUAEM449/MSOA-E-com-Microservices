
import events
import json
import sys
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE_DIR))


class FakeProducer:
    def __init__(self, config):
        self.config = config
        self.messages = []
        self.polled = []

    def produce(self, **kwargs):
        self.messages.append(kwargs)

    def poll(self, timeout):
        self.polled.append(timeout)

    def flush(self, timeout):
        return 0


def test_publish_payment_completed_event(monkeypatch):
    fake = FakeProducer({})

    monkeypatch.setattr(events, "Producer", lambda config: fake)
    monkeypatch.setattr(events, "_producer", None)

    events.publish_event(
        "PaymentCompleted",
        "payments",
        "order-456",
        {
            "amount": 100,
            "method": "CARD",
        },
    )

    assert len(fake.messages) == 1

    message = fake.messages[0]
    payload = json.loads(message["value"])

    assert message["topic"] == "ecommerce-events"
    assert message["key"] == "order-456"

    assert payload["eventId"]
    assert payload["eventType"] == "PaymentCompleted"
    assert payload["source"] == "payments"
    assert payload["orderId"] == "order-456"
    assert payload["data"] == {
        "amount": 100,
        "method": "CARD",
    }
    assert payload["occurredAt"].endswith("Z")
    assert fake.polled == [0]

    events.close_producer()


def test_kafka_failure_does_not_raise_exception(monkeypatch):
    def failing_producer(config):
        raise RuntimeError("Kafka is unavailable")

    monkeypatch.setattr(events, "Producer", failing_producer)
    monkeypatch.setattr(events, "_producer", None)

    events.publish_event(
        "PaymentCompleted",
        "payments",
        "order-789",
        {
            "amount": 50,
            "method": "CARD",
        },
    )


def test_close_producer_flushes_messages(monkeypatch):
    fake = FakeProducer({})

    monkeypatch.setattr(events, "_producer", fake)

    events.close_producer()

    assert events._producer is None
