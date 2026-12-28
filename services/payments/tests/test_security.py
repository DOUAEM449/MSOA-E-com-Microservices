"""Lab 9 - Who may call which endpoint, on the HTTP port (Q4, Q6, Q7)."""

import base64
import importlib
import json
from pathlib import Path

import jwt
import pytest

from keys import (
    PRIVATE_KEY, PUBLIC_KEY, VERIFIER, bearer, new_key_pair, partner, sign_token, user,
)
from security import TokenVerifier
from test_payments import ORDER_PAID, make_client

PAY = {"orderId": "order-001", "method": "CARD"}
BY_ORDER = "/api/payments/order/order-001"
REFUND = "/api/payments/order/order-001/refund"

OWNER = user("user-1")
OTHER = user("user-2")
ADMIN = user("user-admin", "ADMIN")
ACCOUNTANT = partner("payments:read")
STOCK_PARTNER = partner("inventory:read inventory:update", "stock-partner")


@pytest.fixture
def client(db_url):
    """No token by default: each request says who is calling."""
    with make_client(db_url, headers={}) as test_client:
        yield test_client


@pytest.fixture
def paid(client) -> dict:
    resp = client.post("/api/payments", json=PAY, headers=OWNER)
    assert resp.status_code == 201
    return resp.json()


# -- Contract with Auth ------------------------------------------------------

AUTH = Path(__file__).resolve().parents[2] / "auth"


@pytest.mark.skipif(not (AUTH / "tokens.py").exists(), reason="Auth is not in this folder")
def test_tokens_made_by_the_code_of_auth_are_accepted(monkeypatch, tmp_path):
    """Another issuer or claim name in Auth would refuse every payment with 401."""
    (tmp_path / "private.pem").write_bytes(PRIVATE_KEY)
    monkeypatch.setenv("JWT_PRIVATE_KEY_FILE", str(tmp_path / "private.pem"))
    monkeypatch.syspath_prepend(str(AUTH))
    tokens = importlib.import_module("tokens")

    customer = VERIFIER.verify(tokens.user_token({"id": "user-1", "role": "CUSTOMER"}))
    assert (customer.subject, customer.is_user) == ("user-1", True)
    assert not customer.reads_all_payments
    accountant = VERIFIER.verify(tokens.client_token("accounting-partner", ["payments:read"]))
    assert accountant.reads_all_payments and not accountant.is_user


# -- Q7a, Q7b: 401, the caller is unknown --------------------------------------


PROTECTED = [("GET", "/api/payments"), ("GET", BY_ORDER), ("POST", "/api/payments")]


@pytest.mark.parametrize("method, path", PROTECTED)
def test_no_token(client, method, path):
    resp = client.request(method, path, json=PAY if method == "POST" else None)
    assert resp.status_code == 401
    assert resp.json() == {"message": "Authentication required"}
    assert resp.headers["www-authenticate"] == "Bearer"


def _changed_role() -> dict:
    """A real customer token whose payload was edited to say ADMIN."""
    header, payload, signature = user()["Authorization"].split()[1].split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
    claims["role"] = "ADMIN"
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=")
    return bearer(f"{header}.{forged.decode()}.{signature}")


def _hs256_with_the_public_key() -> dict:
    """The classic attack: the public key, known by everyone, used as a secret."""

    def part(value: dict) -> bytes:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=")

    import hashlib
    import hmac

    claims = jwt.decode(
        ADMIN["Authorization"].split()[1], options={"verify_signature": False}
    )
    signed = part({"alg": "HS256", "typ": "JWT"}) + b"." + part(claims)
    signature = hmac.new(PUBLIC_KEY, signed, hashlib.sha256).digest()
    signature = base64.urlsafe_b64encode(signature).rstrip(b"=")
    return bearer((signed + b"." + signature).decode())


def _unsigned() -> dict:
    claims = jwt.decode(
        ADMIN["Authorization"].split()[1], options={"verify_signature": False}
    )
    return bearer(jwt.encode(claims, None, algorithm="none"))


def _without(claim: str) -> dict:
    claims = jwt.decode(
        ADMIN["Authorization"].split()[1], options={"verify_signature": False}
    )
    del claims[claim]
    return bearer(jwt.encode(claims, PRIVATE_KEY, algorithm="RS256"))


def _signed_by_someone_else() -> dict:
    return bearer(sign_token(new_key_pair()[0], "user-admin", role="ADMIN"))


INVALID = {
    "not a JWT": lambda: bearer("token-3f1c2a9e-8b7d-4c1e-9f0a-1234567890ab"),
    "role changed": _changed_role,
    "signed with another key": _signed_by_someone_else,
    "HS256 with the public key": _hs256_with_the_public_key,
    "alg none": _unsigned,
    "other issuer": lambda: user(role="ADMIN", iss="someone-else"),
    "other audience": lambda: user(role="ADMIN", aud="another-api"),
    "no expiry": lambda: _without("exp"),
    "no subject": lambda: _without("sub"),
    "no audience": lambda: _without("aud"),
}


@pytest.mark.parametrize("headers", INVALID.values(), ids=INVALID.keys())
def test_invalid_token(client, headers):
    resp = client.get("/api/payments", headers=headers())
    assert resp.status_code == 401
    assert resp.json() == {"message": "Invalid token"}
    assert resp.headers["www-authenticate"] == 'Bearer error="invalid_token"'


def test_expired_token(client):
    resp = client.get("/api/payments", headers=user(role="ADMIN", ttl=-60))
    assert resp.status_code == 401
    assert resp.json() == {"message": "Token has expired"}


# -- Q7c, Q7d: 403 or success, the caller is known -----------------------------


@pytest.mark.parametrize(
    "headers, status",
    [(OWNER, 403), (STOCK_PARTNER, 403), (ADMIN, 200), (ACCOUNTANT, 200)],
    ids=["customer", "other partner", "admin", "accountant"],
)
def test_list_of_all_payments(client, headers, status):
    assert client.get("/api/payments", headers=headers).status_code == status


@pytest.mark.parametrize(
    "headers, status",
    [(OWNER, 200), (OTHER, 403), (STOCK_PARTNER, 403), (ADMIN, 200), (ACCOUNTANT, 200)],
    ids=["owner", "other customer", "other partner", "admin", "accountant"],
)
def test_payment_of_an_order(client, paid, headers, status):
    resp = client.get(BY_ORDER, headers=headers)
    assert resp.status_code == status
    if status == 200:
        assert resp.json() == paid  # the owner's id is not added to the answer


@pytest.mark.parametrize(
    "headers", [OTHER, ADMIN, ACCOUNTANT, STOCK_PARTNER],
    ids=["other customer", "admin", "accountant", "other partner"],
)
def test_only_the_owner_pays_an_order(client, headers):
    assert client.post("/api/payments", json=PAY, headers=headers).status_code == 403
    assert client.get("/api/payments", headers=ADMIN).json() == []


def test_status_of_the_order_is_not_told_to_another_customer(db_url):
    with make_client(db_url, order=ORDER_PAID, headers=OTHER) as client:
        resp = client.post("/api/payments", json=PAY)
    assert resp.status_code == 403
    assert "PAID" not in resp.text


@pytest.mark.parametrize(
    "headers", [{}, OWNER, ADMIN, ACCOUNTANT],
    ids=["nobody", "owner", "admin", "accountant"],
)
def test_no_token_can_refund_on_the_http_port(client, paid, headers):
    resp = client.post(REFUND, headers=headers)
    assert resp.status_code == 403
    assert client.get(BY_ORDER, headers=ADMIN).json()["status"] == "SUCCESS"


def test_certificate_name_cannot_be_given_in_a_header(client, paid):
    headers = {**ADMIN, "client_names": "orders", "X-Client-Names": "orders"}
    assert client.post(REFUND, headers=headers).status_code == 403


def test_payment_made_before_lab_9_has_no_owner(client, paid):
    with client.app.state.pool.connection() as conn:
        conn.execute("UPDATE payments SET user_id = NULL")
    assert client.get(BY_ORDER, headers=OWNER).status_code == 403
    assert client.get(BY_ORDER, headers=ADMIN).status_code == 200


@pytest.mark.parametrize("path", ["/", "/health"])
def test_public_endpoints(client, path):
    assert client.get(path).status_code == 200


# -- Startup -----------------------------------------------------------------


def test_service_does_not_start_without_the_public_key(monkeypatch, tmp_path):
    monkeypatch.setenv("JWT_PUBLIC_KEY_FILE", str(tmp_path / "missing.pem"))
    with pytest.raises(RuntimeError, match="Public key of Auth not found"):
        TokenVerifier.from_file()


def test_lab_8_database_receives_the_new_column(db_url):
    import psycopg

    from database import SCHEMA_SQL

    with psycopg.connect(db_url) as conn:
        conn.execute(SCHEMA_SQL)  # as Lab 8 created it, without user_id
        conn.execute(
            "INSERT INTO payments (id, order_id, amount, method, status, created_at) "
            "VALUES ('payment-old', 'order-old', 10, 'CARD', 'SUCCESS', now())"
        )
    for _ in range(2):  # starting again changes nothing
        with make_client(db_url, headers=ADMIN) as client:
            assert [p["id"] for p in client.get("/api/payments").json()] == ["payment-old"]
