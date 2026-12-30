import pytest
from fastapi.testclient import TestClient

from main import app


@pytest.fixture
def client(postgres_test_db, monkeypatch, make_token):
    monkeypatch.setenv("INVENTORY_GRPC_ENABLED", "0")
    with TestClient(app) as test_client:
        yield test_client


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_public_endpoints_need_no_token(client):
    assert client.get("/api/inventory/1").status_code == 200


@pytest.mark.parametrize("claims, status", [
    (None, 401),
    ({"role": "ADMIN", "minutes": -5}, 401),
    ({"role": "ADMIN", "iss": "someone"}, 401),
    ({"role": "CUSTOMER"}, 403),
    ({"scope": "payments:read"}, 403),
    ({"scope": "inventory:read"}, 200),
    ({"role": "ADMIN"}, 200),
])
def test_list_inventory(client, make_token, claims, status):
    headers = bearer(make_token(**claims)) if claims else {}
    assert client.get("/api/inventory", headers=headers).status_code == status


def test_partner_scopes(client, make_token):
    read = bearer(make_token(scope="inventory:read"))
    update = bearer(make_token(scope="inventory:update"))
    body = {"quantity": 30}
    assert client.put("/api/inventory/1", json=body, headers=read).status_code == 403
    assert client.put("/api/inventory/1", json=body, headers=update).status_code == 200
    assert client.get("/api/inventory/1").json()["stock"] == 30
    reserve = client.post("/api/inventory/reserve", headers=update,
                          json={"items": [{"productId": 1, "quantity": 1}]})
    assert reserve.status_code == 403


def test_without_public_key_access_is_refused(client, make_token, monkeypatch):
    token = make_token(role="ADMIN")
    monkeypatch.delenv("JWT_PUBLIC_KEY_FILE")
    assert client.get("/api/inventory", headers=bearer(token)).status_code == 503
