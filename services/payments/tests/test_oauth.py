"""Lab 9 - The external accountant, from its credentials to the payments (Q12)."""

import pytest
from fastapi.testclient import TestClient

from dev_auth import create_auth_server
from keys import PRIVATE_KEY, bearer, user
from test_payments import make_client

TOKEN_URL = "/api/auth/oauth/token"
GRANT = {"grant_type": "client_credentials"}
CREDENTIALS = ("accounting-partner", "test-secret")


@pytest.fixture
def auth_server() -> TestClient:
    clients = {"accounting-partner": {"secret": "test-secret", "scopes": {"payments:read"}}}
    return TestClient(create_auth_server(PRIVATE_KEY, clients))


def test_accountant_reads_but_never_writes(auth_server, db_url):
    answer = auth_server.post(TOKEN_URL, data=GRANT, auth=CREDENTIALS)
    assert answer.status_code == 200
    assert answer.json()["scope"] == "payments:read"
    assert answer.json()["expires_in"] == 900
    accountant = bearer(answer.json()["access_token"])

    with make_client(db_url, headers={}) as payments:
        pay = {"orderId": "order-001", "method": "CARD"}
        assert payments.post("/api/payments", json=pay, headers=user()).status_code == 201

        assert len(payments.get("/api/payments", headers=accountant).json()) == 1
        one = payments.get("/api/payments/order/order-001", headers=accountant)
        assert one.status_code == 200

        refund = "/api/payments/order/order-001/refund"
        assert payments.post("/api/payments", json=pay, headers=accountant).status_code == 403
        assert payments.post(refund, headers=accountant).status_code == 403


@pytest.mark.parametrize(
    "auth, form, status, error",
    [
        (None, GRANT, 401, "invalid_client"),
        (("accounting-partner", "wrong"), GRANT, 401, "invalid_client"),
        (("unknown", "test-secret"), GRANT, 401, "invalid_client"),
        (CREDENTIALS, {"grant_type": "password"}, 400, "unsupported_grant_type"),
        (CREDENTIALS, {}, 400, "unsupported_grant_type"),
        (CREDENTIALS, {**GRANT, "scope": "payments:read payments:write"}, 400, "invalid_scope"),
    ],
)
def test_token_refused(auth_server, auth, form, status, error):
    resp = auth_server.post(TOKEN_URL, data=form, auth=auth)
    assert (resp.status_code, resp.json()) == (status, {"error": error})
