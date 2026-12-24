
"""Tests for Lab 5 dynamic service discovery."""

import sys
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from discovery import resolve
from main import create_app


def test_resolve_registered_service():
    registry = {
        "catalog-service": "http://127.0.0.1:8082"
    }

    assert resolve("catalog-service", registry) == "http://127.0.0.1:8082"


def test_resolve_unregistered_service():
    registry = {
        "catalog-service": "http://127.0.0.1:8082"
    }

    assert resolve("payments-service", registry) is None


def test_resolve_uses_updated_address():
    registry = {
        "catalog-service": "http://127.0.0.1:8082"
    }

    first_address = resolve("catalog-service", registry)

    registry["catalog-service"] = "http://127.0.0.1:9192"

    second_address = resolve("catalog-service", registry)

    assert first_address == "http://127.0.0.1:8082"
    assert second_address == "http://127.0.0.1:9192"


def test_resolve_removes_trailing_slash():
    registry = {
        "catalog-service": "http://127.0.0.1:8082/"
    }

    assert resolve("catalog-service", registry) == "http://127.0.0.1:8082"


def test_resolve_empty_registry():
    assert resolve("catalog-service", {}) is None


def test_resolve_empty_service_name():
    registry = {
        "catalog-service": "http://127.0.0.1:8082"
    }

    assert resolve("", registry) is None


def test_resolve_empty_address():
    registry = {
        "catalog-service": ""
    }

    assert resolve("catalog-service", registry) is None


def test_resolve_none_address():
    registry = {
        "catalog-service": None
    }

    assert resolve("catalog-service", registry) is None


def test_gateway_does_not_forward_unregistered_catalog():
    def upstream(request):
        raise AssertionError(f"Unexpected upstream request to {request.url}")

    with TestClient(create_app(transport=httpx.MockTransport(upstream))) as client:
        assert client.get("/registry/services").json() == {}
        response = client.get("/products")
        assert response.status_code == 503
        assert response.json() == {"error": "catalog-service is not registered"}


def test_gateway_discovers_catalog_again_after_address_update():
    requests = []
    active_port = 8082

    def upstream(request):
        requests.append(str(request.url))
        if request.url.port != active_port:
            raise httpx.ConnectError("Connection refused", request=request)
        return httpx.Response(200, json=[{"id": 1}])

    with TestClient(create_app(transport=httpx.MockTransport(upstream))) as client:
        for port in (8082, 9192):
            if port == 9192:
                active_port = port
                stale = client.get("/products")
                assert stale.status_code == 502
                assert "unreachable" in stale.json()["error"]

            registered = client.post("/registry/register", json={
                "name": "catalog-service",
                "address": f"http://127.0.0.1:{port}",
            })
            assert registered.status_code == 200
            response = client.get("/products")
            assert response.status_code == 200
            assert response.json() == [{"id": 1}]

    assert requests == [
        "http://127.0.0.1:8082/products",
        "http://127.0.0.1:8082/products",
        "http://127.0.0.1:9192/products",
    ]
