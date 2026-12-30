"""Lab 9: JWT (Q7), mTLS (Q10), OAuth 2.0 partners (Q12) and refund of cancelled orders."""

import asyncio
import socket
import ssl
import threading
import time

import httpx
import psycopg
import pytest
import uvicorn
from fastapi.testclient import TestClient

import refunds
import serve
import tls
from database import create_pool
from keys import ADMIN, OTHER_KEY, authority, service_folder, token
from main import create_app
from test_orders import make_client  # Catalog and Inventory replaced by fakes

ALICE = token("alice", role="CUSTOMER")
BOB = token("bob", role="CUSTOMER")
ORDER = {
    "userId": "alice",
    "customer": {"name": "Alice", "address": "1 rue", "city": "Rabat"},
    "items": [{"productId": 12, "quantity": 1}],
}


@pytest.fixture
def client(database_url):
    with make_client(database_url) as client:
        client.headers.pop("Authorization")
        yield client


@pytest.fixture
def order_id(client):
    response = client.post("/api/orders", json=ORDER, headers=ALICE)
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.mark.parametrize("headers", [
    {},                                                   # Q7a: no JWT
    {"Authorization": "Bearer not-a-token"},              # Q7b: invalid
    token("alice", role="CUSTOMER", minutes=-5),          # Q7b: expired
    token("alice", role="ADMIN", key=OTHER_KEY),          # signed by somebody else
    token("alice", role="ADMIN", aud="another-api"),
])
def test_unknown_caller_gets_401(client, order_id, headers):
    assert client.get(f"/api/orders/{order_id}", headers=headers).status_code == 401
    assert client.get("/api/orders?userId=alice", headers=headers).status_code == 401
    assert client.post("/api/orders", json=ORDER, headers=headers).status_code == 401
    assert client.post(f"/api/orders/{order_id}/cancel", headers=headers).status_code == 401


def test_customer_cannot_touch_the_orders_of_another(client, order_id):  # Q7c
    assert client.get(f"/api/orders/{order_id}", headers=BOB).status_code == 403
    assert client.get("/api/orders?userId=alice", headers=BOB).status_code == 403
    assert client.post("/api/orders", json=ORDER, headers=BOB).status_code == 403
    assert client.post(f"/api/orders/{order_id}/cancel", headers=BOB).status_code == 403


def test_customer_cannot_mark_the_order_as_paid(client, order_id):
    paid = {"status": "PAID"}
    assert client.patch(f"/api/orders/{order_id}/status", json=paid, headers=ALICE).status_code == 403
    assert client.patch(f"/api/orders/{order_id}/status", json=paid, headers=ADMIN).status_code == 200


def test_allowed_callers(client, order_id):  # Q7d
    for headers in (ALICE, ADMIN):
        assert client.get(f"/api/orders/{order_id}", headers=headers).status_code == 200
        assert len(client.get("/api/orders?userId=alice", headers=headers).json()) == 1
    assert client.post(f"/api/orders/{order_id}/cancel", headers=ALICE).status_code == 200
    assert client.get("/health").status_code == 200


def test_external_partner_has_no_access_to_orders(client, order_id):  # Q12
    partner = token("accountant", scope="payments:read")
    assert client.get(f"/api/orders/{order_id}", headers=partner).status_code == 403
    assert client.get("/api/orders?userId=accountant", headers=partner).status_code == 403


def test_service_does_not_start_without_the_public_key(database_url, monkeypatch):
    monkeypatch.setenv("JWT_PUBLIC_KEY_FILE", "missing.pem")
    with pytest.raises(RuntimeError, match="Public key"):
        with TestClient(create_app(database_url=database_url)):
            pass


@pytest.fixture
def mtls(client):
    """Orders on a real mTLS port, with its team CA and an unknown one."""
    team, rogue = authority("Team CA"), authority("Rogue CA")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = serve.mtls_config(client.app, service_folder(team, team, "orders"), "127.0.0.1", port)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.02)

    def connect(name=None, ca=team):
        if name is None:
            context = ssl.create_default_context(cafile=str(config.ssl_ca_certs))
        else:
            context = tls.client_context(service_folder(ca, team, name))
        return httpx.Client(base_url=f"https://localhost:{port}", verify=context)

    yield connect, rogue
    server.should_exit = True
    thread.join()


def test_mtls_identifies_the_service(mtls, order_id):  # Q10a
    connect, _ = mtls
    url = f"/api/orders/{order_id}"
    with connect("payments") as payments, connect("shipping") as shipping:
        assert payments.get(url).status_code == 200
        # Shipping has a trusted certificate, but may not say that an order is paid.
        assert shipping.patch(f"{url}/status", json={"status": "PAID"}).status_code == 403
        assert payments.patch(f"{url}/status", json={"status": "PAID"}).status_code == 200
        assert payments.patch(f"{url}/status", json={"status": "SHIPPED"}).status_code == 403
        assert shipping.patch(f"{url}/status", json={"status": "SHIPPED"}).status_code == 200
        assert payments.post(f"{url}/cancel").status_code == 403


def test_mtls_refuses_other_clients(mtls, order_id):  # Q10b, Q10c
    connect, rogue = mtls
    for client in (connect(), connect("payments", rogue)):
        with client, pytest.raises(httpx.TransportError):
            client.get("/health")
    with connect("catalog") as catalog:  # our CA, but not a caller of Orders
        # A token stolen by an internal service does not help either.
        assert catalog.get(f"/api/orders/{order_id}", headers=ADMIN).status_code == 403


def test_cancelled_order_is_refunded_once_payments_answers(client, order_id, database_url):
    assert client.post(f"/api/orders/{order_id}/cancel", headers=ALICE).status_code == 200
    calls, answers = [], [None, 409, 200]

    def payments(request):
        calls.append(request.url.path)
        answer = answers.pop(0)
        if answer is None:
            raise httpx.ConnectError("Payments is stopped")
        return httpx.Response(answer, json={})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(payments)) as http:
            for _ in range(4):  # the last one has nothing to send
                await refunds.send_pending(database, http, "http://payments")
                with database.connection() as connection:
                    connection.execute("UPDATE order_refunds SET next_try = now()")

    database = create_pool(database_url)
    database.open(wait=True)
    asyncio.run(run())
    database.close()
    assert calls == [f"/api/payments/order/{order_id}/refund"] * 3
    with psycopg.connect(database_url) as connection:
        assert connection.execute("SELECT state, attempts FROM order_refunds").fetchall() == [("REFUNDED", 2)]
