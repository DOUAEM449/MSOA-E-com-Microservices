"""Lab 9 - mTLS between Orders and Payments, with real TLS connections (Q9, Q10)."""

import ssl
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from generate_certs import create_ca, generate
from keys import VERIFIER, user
from main import create_app
from mtls_server import server_config
from test_payments import ORDER_PENDING, FakePublisher, make_client

REFUND = "/api/payments/order/order-001/refund"


@pytest.fixture(scope="module")
def certs(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("certs")
    generate(folder, create_ca("MSOA internal CA"))
    return folder


@contextmanager
def mtls_server(app):
    """Serves app with the certificate in TLS_DIR, and gives its URL."""
    running = uvicorn.Server(server_config(app, host="127.0.0.1", port=0))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not running.started:
        assert thread.is_alive() and time.monotonic() < deadline, "server did not start"
        time.sleep(0.05)
    port = running.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"https://localhost:{port}"
    finally:
        running.should_exit = True
        thread.join(timeout=20)


@pytest.fixture
def server(db_url, certs, monkeypatch):
    """The real server, with a paid order that has been cancelled since."""
    order = dict(ORDER_PENDING)
    with make_client(db_url, order=order, headers=user()) as client:
        paid = client.post("/api/payments", json={"orderId": "order-001", "method": "CARD"})
        assert paid.status_code == 201
    order["status"] = "CANCELLED"

    monkeypatch.setenv("TLS_DIR", str(certs / "server"))
    with mtls_server(make_client(db_url, order=order).app) as url:
        yield url


def client_with(certs: Path, name: str = "") -> httpx.Client:
    context = ssl.create_default_context(cafile=str(certs / "ca.crt"))
    if name:
        context.load_cert_chain(certs / f"{name}.crt", certs / f"{name}.key")
    return httpx.Client(verify=context, timeout=10)


def test_orders_certificate_can_refund(server, certs):
    with client_with(certs, "orders") as orders:
        first, second = orders.post(server + REFUND), orders.post(server + REFUND)
    assert first.status_code == second.status_code == 200
    assert first.json()["status"] == "REFUNDED"


@pytest.mark.parametrize("name", ["", "untrusted-orders"], ids=["none", "untrusted"])
def test_connection_refused(server, certs, name):
    """Rejected by TLS: there is no HTTP answer at all."""
    with client_with(certs, name) as client, pytest.raises(httpx.TransportError):
        client.post(server + REFUND)


def test_shipping_certificate_is_trusted_but_cannot_refund(server, certs):
    with client_with(certs, "shipping") as shipping:
        assert shipping.get(server + "/health").status_code == 200
        assert shipping.post(server + REFUND).status_code == 403


def test_orders_certificate_does_not_replace_a_token(server, certs):
    with client_with(certs, "orders") as orders:
        assert orders.get(server + "/api/payments").status_code == 401


def test_client_verifies_the_server_too(server):
    """The other half of mutual TLS: our CA is unknown to a default client."""
    with httpx.Client() as client, pytest.raises(httpx.ConnectError):
        client.get(server + "/health")


def test_plain_http_is_refused(server):
    with httpx.Client() as client, pytest.raises(httpx.TransportError):
        client.get(server.replace("https", "http") + "/health")


def test_payments_shows_its_certificate_to_orders(db_url, certs, monkeypatch):
    """The other direction: Orders knows that Payments reads the order and marks it PAID."""
    monkeypatch.setenv("TLS_DIR", str(certs / "server"))
    orders, callers = FastAPI(), []

    @orders.api_route("/api/orders/{path:path}", methods=["GET", "PATCH"])
    def order(request: Request) -> dict:
        callers.append((request.method, request.state.client_names[0]))
        return ORDER_PENDING

    with mtls_server(orders) as orders_url:
        app = create_app(
            database_url=db_url,
            orders_url=orders_url,
            shipment_publisher=FakePublisher(),
            publish_events=False,
            token_verifier=VERIFIER,
        )
        with TestClient(app, headers=user()) as client:
            paid = client.post("/api/payments", json={"orderId": "order-001", "method": "CARD"})

    assert paid.status_code == 201
    assert callers == [("GET", "payments"), ("PATCH", "payments")]
