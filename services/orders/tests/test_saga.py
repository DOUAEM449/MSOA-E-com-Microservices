import json
import sys
from pathlib import Path

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import outbox  # noqa: E402
import saga  # noqa: E402
from database import create_pool, initialize_database  # noqa: E402
from main import create_app  # noqa: E402
from keys import ADMIN  # noqa: E402

ORDER = {
    "userId": "u1",
    "customer": {"name": "A", "address": "B", "city": "C"},
    "items": [{"productId": 1, "quantity": 2}],
}


class Inventory:
    """Behaves like Amal's service: reserve/release are idempotent per orderId."""

    def __init__(self):
        self.stock, self.orders = 10, {}
        self.reserve_answer_lost = self.down = False

    def __call__(self, request):
        path = request.url.path
        if path.startswith("/products/"):
            return httpx.Response(200, json={"id": 1, "name": "Mouse", "price": 5.0})
        if self.down:
            raise httpx.ConnectError("down")
        order_id = json.loads(request.content)["orderId"]
        if path.endswith("/reserve"):
            self.orders[order_id] = "RESERVED"
            self.stock -= 2
            if self.reserve_answer_lost:
                self.down = True  # stock taken, then the service stops answering
                raise httpx.ReadTimeout("lost")
        elif self.orders.get(order_id) == "RESERVED":
            self.orders[order_id] = "RELEASED"
            self.stock += 2
        return httpx.Response(200, json={"success": True})


@pytest.fixture
def setup(database_url):
    inventory = Inventory()
    app = create_app(
        database_url=database_url, catalog_url="http://c", inventory_url="http://i",
        http_transport=httpx.MockTransport(inventory), inventory_transport="rest",
    )
    with TestClient(app, headers=ADMIN) as client, psycopg.connect(database_url, autocommit=True) as sql:
        yield client, inventory, sql


def states(sql):
    return [row[0] for row in sql.execute("SELECT state FROM order_sagas")]


def events(sql):
    rows = sql.execute("SELECT event FROM order_outbox ORDER BY id")
    return [(row[0]["eventType"], row[0]["data"].get("to")) for row in rows]


def recover(client):
    app = client.app
    client.portal.call(saga.recover, app.state.database, app.state.inventory, 0)


def test_success_then_cancel(setup):
    client, inventory, sql = setup
    order = client.post("/api/orders", json=ORDER).json()
    assert (inventory.stock, states(sql)) == (8, ["COMPLETED"])
    assert client.post(f"/api/orders/{order['id']}/cancel").status_code == 200
    assert (inventory.stock, states(sql)) == (10, ["COMPENSATED"])
    assert events(sql) == [("OrderCreated", None), ("OrderStatusChanged", "CANCELLED")]


def test_order_not_saved_releases_stock_and_sends_no_event(setup):
    client, inventory, sql = setup
    sql.execute("ALTER TABLE order_items ADD CHECK (quantity > 1000)")
    assert client.post("/api/orders", json=ORDER).status_code == 500
    assert (inventory.stock, states(sql), events(sql)) == (10, ["COMPENSATED"], [])
    assert client.get("/api/orders?userId=u1").json() == []


def test_lost_reservation_is_released_by_recovery_once(setup):
    client, inventory, sql = setup
    inventory.reserve_answer_lost = True
    assert client.post("/api/orders", json=ORDER).status_code == 504
    assert (inventory.stock, states(sql)) == (8, ["COMPENSATING"])

    inventory.down = False
    recover(client)
    recover(client)
    assert (inventory.stock, states(sql)) == (10, ["COMPENSATED"])


def test_crash_during_cancellation_is_finished_by_recovery(setup):
    client, inventory, sql = setup
    order = client.post("/api/orders", json=ORDER).json()
    # state left by a replica that died before calling Inventory
    sql.execute("UPDATE orders SET status = 'CANCELLED'")
    sql.execute("UPDATE order_sagas SET state = 'COMPENSATING', cancelled_from = 'PAID'")
    recover(client)
    assert (inventory.stock, inventory.orders[order["id"]]) == (10, "RELEASED")
    assert events(sql)[-1] == ("OrderStatusChanged", "CANCELLED")


def test_failed_cancellation_restores_saga_and_can_be_retried(setup):
    client, inventory, sql = setup
    order = client.post("/api/orders", json=ORDER).json()
    inventory.down = True
    assert client.post(f"/api/orders/{order['id']}/cancel").status_code == 503
    assert states(sql) == ["COMPLETED"]
    inventory.down = False
    assert client.post(f"/api/orders/{order['id']}/cancel").status_code == 200
    assert inventory.stock == 10


def test_compensated_saga_refuses_the_order(database_url):
    with create_pool(database_url) as database:
        initialize_database(database)
        saga.start(database, "o1", [])
        saga.compensated(database, "o1")
        with pytest.raises(saga.SagaAborted), database.connection() as connection:
            saga.complete(connection, "o1")


class FakeProducer:
    def __init__(self, ok):
        self.ok, self.sent, self.callbacks = ok, [], []

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, json.loads(value)))
        self.callbacks.append(on_delivery)

    def flush(self, _timeout):
        for callback in self.callbacks:
            callback(None if self.ok else "kafka down", None)


def test_outbox_keeps_events_until_kafka_confirms(setup):
    client, _, sql = setup
    order = client.post("/api/orders", json=ORDER).json()
    database = client.app.state.database

    assert outbox.publish_pending(database, FakeProducer(ok=False), "t") is False
    assert len(events(sql)) == 1
    producer = FakeProducer(ok=True)
    assert outbox.publish_pending(database, producer, "t") is True
    assert events(sql) == []
    topic, key, event = producer.sent[0]
    assert (topic, key, event["source"], event["data"]["total"]) == ("t", order["id"], "orders", 10.0)
