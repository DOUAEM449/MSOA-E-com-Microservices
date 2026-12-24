"""Lab 8 - Payments as a participant of the saga: lost answers, refund, events."""

import asyncio
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import payments_service
from keys import OWNER_AND_ADMIN, VERIFIER
from main import create_app
from security import orders_service
from test_payments import ORDER_PENDING, FakePublisher

ORDERS_URL = "http://orders.test"
PAY = {"orderId": "order-001", "method": "CARD"}
REFUND_URL = "/api/payments/order/order-001/refund"


class FakeOrders:
    """
    An Orders service that keeps the status of one order.

    lost_answer:  it receives the PATCH but its answer never arrives
    applies:      whether that PATCH changed the order
    down:         it cannot be reached
    down_after_patch: it stops after having received the PATCH
    """

    def __init__(self) -> None:
        self.status = "PENDING_PAYMENT"
        self.lost_answer = False
        self.applies = True
        self.down = False
        self.down_after_patch = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("Orders is down")
        if request.method == "PATCH":
            if self.status not in ("PENDING_PAYMENT", "PAID"):
                return httpx.Response(409, json={"message": "Invalid transition"})
            if self.applies:
                self.status = "PAID"
            if self.down_after_patch:
                self.down = True
            if self.lost_answer:
                raise httpx.ReadTimeout("no answer")
        return httpx.Response(200, json={**ORDER_PENDING, "status": self.status})


@pytest.fixture
def orders() -> FakeOrders:
    return FakeOrders()


@pytest.fixture
def publisher() -> FakePublisher:
    return FakePublisher()


@pytest.fixture
def client(db_url: str, orders, publisher):
    app = create_app(
        database_url=db_url,
        orders_url=ORDERS_URL,
        http_transport=httpx.MockTransport(orders),
        shipment_publisher=publisher,
        publish_events=False,  # the events stay in payments_outbox
        token_verifier=VERIFIER,
    )
    # These tests are about the refund itself, not about the certificate of the
    # caller (see test_mtls.py).
    app.dependency_overrides[orders_service] = lambda: None
    with TestClient(app, headers=OWNER_AND_ADMIN) as test_client:
        yield test_client


def settle(client: TestClient, orders: FakeOrders, publisher=None, older_than=0) -> int:
    """Run the periodic job once, without waiting."""

    async def run() -> int:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(orders)
        ) as http_client:
            return await payments_service.settle_stale_payments(
                client.app.state.pool, http_client, ORDERS_URL, publisher, older_than
            )

    return asyncio.run(run())


def stored(client: TestClient) -> Optional[dict]:
    resp = client.get("/api/payments/order/order-001")
    return resp.json() if resp.status_code == 200 else None


def events(client: TestClient) -> list:
    """The events written in the outbox, oldest first."""
    with client.app.state.pool.connection() as conn:
        rows = conn.execute("SELECT event FROM payments_outbox ORDER BY id").fetchall()
    return [row["event"] for row in rows]


def types(client: TestClient) -> list:
    return [event["eventType"] for event in events(client)]


# -- Lost answers ------------------------------------------------------------


def test_lost_answer_but_order_is_paid_keeps_the_payment(client, orders):
    """Before Lab 8 the payment was deleted although the order was PAID."""
    orders.lost_answer = True
    resp = client.post("/api/payments", json=PAY)

    assert resp.status_code == 201
    assert resp.json()["status"] == "SUCCESS"
    assert orders.status == "PAID"
    assert types(client) == ["PaymentCompleted"]


def test_no_answer_at_all_leaves_the_payment_pending(client, orders, publisher):
    orders.lost_answer = orders.down_after_patch = True
    resp = client.post("/api/payments", json=PAY)

    assert resp.status_code == 503
    assert "being verified" in resp.json()["message"]
    assert stored(client)["status"] == "PENDING"
    assert events(client) == [] and publisher.messages == []


def test_pending_payment_is_completed_when_orders_is_back(client, orders, publisher):
    orders.lost_answer = orders.down_after_patch = True
    client.post("/api/payments", json=PAY)

    assert settle(client, orders, publisher) == 1  # Orders still down
    assert stored(client)["status"] == "PENDING"

    orders.down = orders.lost_answer = orders.down_after_patch = False
    assert settle(client, orders, publisher) == 1
    assert stored(client)["status"] == "SUCCESS"
    assert types(client) == ["PaymentCompleted"]
    assert len(publisher.messages) == 1

    assert settle(client, orders, publisher) == 0  # nothing left to do
    assert len(events(client)) == 1


def test_pending_payment_is_retried_when_the_order_was_not_paid(client, orders):
    orders.lost_answer = orders.down_after_patch = True
    orders.applies = False
    client.post("/api/payments", json=PAY)
    assert orders.status == "PENDING_PAYMENT"

    orders.down = orders.lost_answer = orders.down_after_patch = False
    orders.applies = True
    settle(client, orders)
    assert orders.status == "PAID"
    assert stored(client)["status"] == "SUCCESS"


def test_pending_payment_of_a_cancelled_order_is_abandoned(client, orders):
    orders.lost_answer = orders.down_after_patch = True
    client.post("/api/payments", json=PAY)

    orders.down = False
    orders.status = "CANCELLED"
    settle(client, orders)
    assert stored(client) is None
    assert types(client) == ["PaymentFailed"]


def test_recent_pending_payment_is_left_alone(client, orders):
    """It may belong to a request that is still running on another replica."""
    orders.lost_answer = orders.down_after_patch = True
    client.post("/api/payments", json=PAY)
    orders.down = False
    assert settle(client, orders, older_than=30) == 0


def test_stale_payment_is_claimed_by_one_replica_only(client, orders):
    orders.lost_answer = orders.down_after_patch = True
    client.post("/api/payments", json=PAY)
    pool = client.app.state.pool
    with pool.connection() as conn:
        conn.execute("UPDATE payments SET updated_at = now() - interval '1 minute'")

    with ThreadPoolExecutor(4) as replicas:
        claims = list(
            replicas.map(lambda _: payments_service._claim_stale(pool, 30), range(4))
        )
    assert sorted(len(claim) for claim in claims) == [0, 0, 0, 1]


# -- Compensation: refund ----------------------------------------------------


def test_refund_after_cancellation(client, orders):
    paid = client.post("/api/payments", json=PAY).json()
    orders.status = "CANCELLED"
    resp = client.post(REFUND_URL)

    assert resp.status_code == 200
    assert resp.json() == {**paid, "status": "REFUNDED"}
    assert stored(client)["status"] == "REFUNDED"
    assert types(client) == ["PaymentCompleted", "PaymentRefunded"]
    assert events(client)[1]["orderId"] == "order-001"
    assert events(client)[1]["data"] == {
        "paymentId": paid["id"], "amount": 16998, "method": "CARD",
    }


def test_refund_is_idempotent(client, orders):
    client.post("/api/payments", json=PAY)
    orders.status = "CANCELLED"
    first, second = client.post(REFUND_URL), client.post(REFUND_URL)

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert types(client).count("PaymentRefunded") == 1


def test_concurrent_refunds_publish_one_event(client, orders):
    client.post("/api/payments", json=PAY)
    orders.status = "CANCELLED"
    with ThreadPoolExecutor(6) as callers:
        responses = list(callers.map(lambda _: client.post(REFUND_URL), range(6)))

    assert [resp.status_code for resp in responses] == [200] * 6
    assert {resp.json()["status"] for resp in responses} == {"REFUNDED"}
    assert types(client).count("PaymentRefunded") == 1


@pytest.mark.parametrize("status", ["PAID", "SHIPPED", "DELIVERED"])
def test_refund_refused_when_order_is_not_cancelled(client, orders, status):
    client.post("/api/payments", json=PAY)
    orders.status = status
    resp = client.post(REFUND_URL)

    assert resp.status_code == 409
    assert "not cancelled" in resp.json()["message"]
    assert stored(client)["status"] == "SUCCESS"
    assert "PaymentRefunded" not in types(client)


def test_refund_without_payment_returns_404(client):
    assert client.post(REFUND_URL).status_code == 404


def test_refund_of_a_pending_payment_returns_409(client, orders):
    orders.lost_answer = orders.down_after_patch = True
    client.post("/api/payments", json=PAY)
    assert client.post(REFUND_URL).status_code == 409


def test_refund_when_orders_is_down_returns_503(client, orders):
    client.post("/api/payments", json=PAY)
    orders.down = True
    assert client.post(REFUND_URL).status_code == 503
    assert stored(client)["status"] == "SUCCESS"


# -- Local transaction and events --------------------------------------------


def test_concurrent_payments_of_one_order(client):
    with ThreadPoolExecutor(6) as callers:
        responses = list(
            callers.map(lambda _: client.post("/api/payments", json=PAY), range(6))
        )
    assert sorted(resp.status_code for resp in responses) == [201] + [409] * 5
    assert types(client) == ["PaymentCompleted"]


def test_refused_payment_publishes_payment_failed(client, orders):
    orders.lost_answer = False

    def cancelled_between_get_and_patch(request: httpx.Request) -> httpx.Response:
        resp = orders(request)
        orders.status = "CANCELLED"
        return resp

    client.app.state.http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(cancelled_between_get_and_patch)
    )
    resp = client.post("/api/payments", json=PAY)

    assert resp.status_code == 409
    assert stored(client) is None
    assert types(client) == ["PaymentFailed"]
    assert "can no longer be paid" in events(client)[0]["data"]["reason"]


def test_payments_survive_a_restart(db_url, orders):
    def new_client() -> TestClient:
        return TestClient(
            create_app(
                database_url=db_url,
                orders_url=ORDERS_URL,
                http_transport=httpx.MockTransport(orders),
                shipment_publisher=FakePublisher(),
                publish_events=False,
                token_verifier=VERIFIER,
            ),
            headers=OWNER_AND_ADMIN,
        )

    with new_client() as first:
        payment = first.post("/api/payments", json=PAY).json()
    with new_client() as second:
        assert stored(second) == payment


def test_database_error_returns_503(client, monkeypatch):
    def unavailable(_pool):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(payments_service, "list_payments", unavailable)
    resp = client.get("/api/payments")
    assert resp.status_code == 503
    assert resp.json() == {"message": "Payments database is unavailable"}
