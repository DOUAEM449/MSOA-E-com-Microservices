"""Lab 5 Problem 3: every client request is reported to Analytics."""

import json

from test_gateway import SERVICES, Backend, make_client


def activities(backend):
    return [json.loads(r.content) for r in backend.requests if r.url.path == "/activity"]


def test_activity_uses_the_address_of_the_registry(monkeypatch):
    monkeypatch.delenv("ANALYTICS_SERVICE_URL", raising=False)
    backend = Backend()
    with make_client(backend, SERVICES) as client:
        client.get("/products")  # Analytics not registered yet: nothing sent
        client.post("/registry/register",
                    json={"name": "analytics-service", "address": "http://analytics.test"})
        assert client.get("/products").status_code == 200
    sent = [a for a in activities(backend) if a["path"] == "/products"]
    assert [(a["method"], a["statusCode"]) for a in sent] == [("GET", 200)]


def test_health_is_not_an_activity():
    backend = Backend()
    services = {**SERVICES, "analytics-service": "http://analytics.test"}
    with make_client(backend, services) as client:
        assert client.get("/health").status_code == 200
    assert activities(backend) == []
