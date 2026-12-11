"""Lab 5 — P1 5c (Youssef): HTTP transparency of the gateway, 502 / 504, X-Forwarded-*."""

import json
import socket
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import create_app

SERVICES = {"orders-service": "http://orders.test", "catalog-service": "http://catalog.test"}


class Recorder:
    """Fake backend that records the request and returns a chosen response."""

    def __init__(self, response: httpx.Response = None):
        self.seen = []
        self.response = response or httpx.Response(200, json={"ok": True})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        return self.response


def client_for(handler, services=SERVICES, timeout=None) -> TestClient:
    return TestClient(create_app(services=services, transport=httpx.MockTransport(handler), timeout=timeout))


# ── Request: method, path, query, body and headers are preserved ──


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "PATCH", "DELETE"])
def test_method_path_query_and_body_are_preserved(method):
    backend = Recorder()
    body = b'{"status": "PAID"}' if method in ("POST", "PUT", "PATCH") else b""
    with client_for(backend) as client:
        client.request(method, "/api/orders/o-1/status?userId=u-1&x=a%20b", content=body,
                       headers={"Content-Type": "application/json"} if body else {})
    sent = backend.seen[0]
    assert sent.method == method
    assert str(sent.url) == "http://orders.test/api/orders/o-1/status?userId=u-1&x=a%20b"
    assert sent.content == body


def test_end_to_end_headers_are_forwarded():
    backend = Recorder()
    with client_for(backend) as client:
        client.get("/api/orders", headers={
            "Authorization": "Bearer token-123",
            "Accept": "application/json",
            "Accept-Language": "fr",
            "X-Request-Id": "req-42",
        })
    sent = backend.seen[0].headers
    assert sent["authorization"] == "Bearer token-123"
    assert sent["accept"] == "application/json"
    assert sent["accept-language"] == "fr"
    assert sent["x-request-id"] == "req-42"
    assert sent["host"] == "orders.test"  # Host is the service's, not the gateway's


def test_hop_by_hop_headers_are_not_forwarded():
    backend = Recorder()
    with client_for(backend) as client:
        client.get("/api/orders", headers={
            "Connection": "keep-alive, X-Secret-Hop",
            "Keep-Alive": "timeout=5",
            "TE": "trailers",
            "Proxy-Authorization": "Basic abc",
            "X-Secret-Hop": "only-for-this-connection",
        })
    sent = backend.seen[0].headers
    for name in ("keep-alive", "te", "proxy-authorization", "x-secret-hop"):
        assert name not in sent, name


def test_x_forwarded_headers_are_added():
    backend = Recorder()
    with client_for(backend) as client:
        client.get("/products", headers={"Host": "shop.local:8080"})
    sent = backend.seen[0].headers
    assert sent["x-forwarded-for"] == "testclient"
    assert sent["x-forwarded-proto"] == "http"
    assert sent["x-forwarded-host"] == "shop.local:8080"


def test_x_forwarded_for_keeps_the_existing_chain():
    backend = Recorder()
    with client_for(backend) as client:
        client.get("/products", headers={"X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https"})
    sent = backend.seen[0].headers
    assert sent["x-forwarded-for"] == "203.0.113.7, testclient"
    assert sent["x-forwarded-proto"] == "https"


# ── Response: status, body and headers are returned unchanged ──


@pytest.mark.parametrize("status", [200, 201, 204, 400, 401, 404, 409, 500])
def test_status_code_and_body_are_returned_unchanged(status):
    body = b"" if status == 204 else json.dumps({"message": f"answer {status}"}).encode()
    backend = Recorder(httpx.Response(status, content=body, headers={"Content-Type": "application/json"}))
    with client_for(backend) as client:
        r = client.post("/api/orders", json={"x": 1})
    assert r.status_code == status
    assert r.content == body


def test_response_headers_are_returned_but_not_hop_by_hop():
    upstream = httpx.Response(
        201, json={"id": "o-1"},
        headers={"Location": "/api/orders/o-1", "X-Service": "orders", "Set-Cookie": "a=1",
                 "Connection": "close", "Keep-Alive": "timeout=5"},
    )
    with client_for(Recorder(upstream)) as client:
        r = client.post("/api/orders", json={})
    assert r.headers["location"] == "/api/orders/o-1"
    assert r.headers["x-service"] == "orders"
    assert r.headers["set-cookie"] == "a=1"
    assert "keep-alive" not in r.headers


def test_redirect_is_returned_to_the_client_not_followed():
    upstream = httpx.Response(307, headers={"Location": "/products/"})
    with client_for(Recorder(upstream)) as client:
        r = client.get("/products", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/products/"


# ── Errors produced by the gateway ──


def test_service_down_returns_502():
    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)

    with client_for(refuse) as client:
        r = client.get("/products")
    assert r.status_code == 502
    assert r.json() == {"error": "Upstream service at http://catalog.test is unreachable"}


def test_service_timeout_returns_504():
    def too_slow(request):
        raise httpx.ReadTimeout("no answer", request=request)

    with client_for(too_slow) as client:
        r = client.get("/products")
    assert r.status_code == 504
    assert r.json() == {"error": "Upstream service at http://catalog.test timed out"}


def test_real_closed_port_returns_502():
    """Same check over a real socket: nothing listens on the chosen port."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(services={"catalog-service": f"http://127.0.0.1:{port}"}, timeout=5)
    with TestClient(app) as client:
        r = client.get("/products")
    assert r.status_code in (502, 504)  # Windows may hit the timeout before the refusal
    assert "error" in r.json()
