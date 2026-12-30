"""Lab 9 (Q6): the Gateway passes the JWT on, and protects its own registry."""

from test_gateway import SERVICES, Backend, make_client


def test_token_reaches_the_service_unchanged():
    backend = Backend()
    with make_client(backend) as client:
        client.get("/api/orders/1", headers={"Authorization": "Bearer abc.def.ghi"})
    assert backend.requests[0].headers["authorization"] == "Bearer abc.def.ghi"


def test_answers_of_the_services_are_not_changed():
    backend = Backend(401, {"message": "Authentication required."}, {"WWW-Authenticate": "Bearer"})
    with make_client(backend) as client:
        response = client.get("/api/orders/1")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_registry_needs_its_token_when_one_is_set(monkeypatch):
    monkeypatch.setenv("REGISTRY_TOKEN", "team-value")
    body = {"name": "orders-service", "address": "http://attacker.test"}
    with make_client(Backend()) as client:
        assert client.post("/registry/register", json=body).status_code == 403
        assert client.post("/registry/register", json=body,
                           headers={"X-Registry-Token": "wrong"}).status_code == 403
        assert client.get("/registry/services").json()["orders-service"] == SERVICES["orders-service"]
        assert client.post("/registry/register", json=body,
                           headers={"X-Registry-Token": "team-value"}).status_code == 200


def test_clients_cannot_invent_activities():
    backend = Backend()
    services = {**SERVICES, "analytics-service": "http://analytics.test"}
    with make_client(backend, services) as client:
        assert client.post("/activity", json={"path": "/fake"}).status_code == 405
    assert all(b"/fake" not in request.content for request in backend.requests)
