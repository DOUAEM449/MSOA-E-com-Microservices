import pytest
from fastapi.testclient import TestClient
from main import app


@pytest.fixture
def client(postgres_test_db, monkeypatch, make_token):
    monkeypatch.setenv("INVENTORY_GRPC_ENABLED", "0")

    with TestClient(app) as test_client:
        test_client.headers["Authorization"] = f"Bearer {make_token(role='ADMIN')}"
        yield test_client


def test_home(client):
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["service"] == "Inventory"


def test_get_stock(client):
    response = client.get("/api/inventory/1")

    assert response.status_code == 200
    assert response.json()["stock"] == 12


def test_product_not_found(client):
    response = client.get("/api/inventory/99")

    assert response.status_code == 404


def test_check_available_stock(client):
    response = client.post(
        "/api/inventory/check",
        json={
            "items": [
                {"productId": 1, "quantity": 2}
            ]
        }
    )

    assert response.status_code == 200
    assert response.json()["available"] is True


def test_check_insufficient_stock(client):
    response = client.post(
        "/api/inventory/check",
        json={
            "items": [
                {"productId": 1, "quantity": 100}
            ]
        }
    )

    assert response.status_code == 200
    assert response.json()["available"] is False


def test_reserve_stock(client):
    response = client.post(
        "/api/inventory/reserve",
        json={
            "items": [
                {"productId": 1, "quantity": 2}
            ]
        }
    )

    assert response.status_code == 200
    assert response.json()["success"] is True

    stock = client.get("/api/inventory/1")
    assert stock.json()["stock"] == 10


def test_reservation_atomicity(client):
    response = client.post(
        "/api/inventory/reserve",
        json={
            "items": [
                {"productId": 1, "quantity": 2},
                {"productId": 2, "quantity": 100}
            ]
        }
    )

    assert response.status_code == 409

    # Both products must remain unchanged.
    stock1 = client.get("/api/inventory/1")
    assert stock1.json()["stock"] == 12

    stock2 = client.get("/api/inventory/2")
    assert stock2.json()["stock"] == 20


def test_release_stock(client):
    reservation = client.post(
        "/api/inventory/reserve",
        json={
            "items": [
                {"productId": 1, "quantity": 2}
            ]
        }
    )
    assert reservation.status_code == 200

    response = client.post(
        "/api/inventory/release",
        json={
            "items": [
                {"productId": 1, "quantity": 2}
            ]
        }
    )

    assert response.status_code == 200
    assert response.json()["success"] is True

    stock = client.get("/api/inventory/1")
    assert stock.json()["stock"] == 12

def test_saga_reserve_and_release_are_idempotent(postgres_test_db):
    import stock_logic

    stock_logic.reserve({1: 2}, "order-a")
    stock_logic.reserve({1: 2}, "order-a")
    assert stock_logic.get_stock(1) == 10

    stock_logic.release({1: 2}, "order-a")
    stock_logic.release({1: 2}, "order-a")
    assert stock_logic.get_stock(1) == 12


def test_saga_release_before_reserve_blocks_late_reserve(postgres_test_db):
    import pytest
    import stock_logic

    stock_logic.release({1: 2}, "order-b")
    with pytest.raises(stock_logic.ReservationReleased):
        stock_logic.reserve({1: 2}, "order-b")
    assert stock_logic.get_stock(1) == 12


def test_saga_failed_reserve_leaves_no_reservation(postgres_test_db):
    import pytest
    import stock_logic

    with pytest.raises(stock_logic.InsufficientStock):
        stock_logic.reserve({1: 999}, "order-c")
    stock_logic.reserve({1: 1}, "order-c")
    assert stock_logic.get_stock(1) == 11
