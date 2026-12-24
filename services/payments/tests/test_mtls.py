"""Lab 9 - Refund over mTLS, with real TLS connections (Q9, Q10)."""

import ssl
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

from generate_certs import generate
from keys import user
from mtls_server import server_config
from test_payments import ORDER_PENDING, make_client

REFUND = "/api/payments/order/order-001/refund"


@pytest.fixture(scope="module")
def certs(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("certs")
    generate(folder)
    return folder


@pytest.fixture
def server(db_url, certs, monkeypatch):
    """The real server, with a paid order that has been cancelled since."""
    order = dict(ORDER_PENDING)
    with make_client(db_url, order=order, headers=user()) as client:
        paid = client.post("/api/payments", json={"orderId": "order-001", "method": "CARD"})
        assert paid.status_code == 201
    order["status"] = "CANCELLED"

    monkeypatch.setenv("TLS_CERT_FILE", str(certs / "payments.crt"))
    monkeypatch.setenv("TLS_KEY_FILE", str(certs / "payments.key"))
    monkeypatch.setenv("TLS_CA_FILE", str(certs / "ca.crt"))
    app = make_client(db_url, order=order).app
    running = uvicorn.Server(server_config(app, host="127.0.0.1", port=0))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not running.started:
        assert thread.is_alive() and time.monotonic() < deadline, "server did not start"
        time.sleep(0.05)
    port = running.servers[0].sockets[0].getsockname()[1]
    yield f"https://localhost:{port}"
    running.should_exit = True
    thread.join(timeout=20)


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
