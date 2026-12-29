"""Lab 9, problem 4: OAuth 2.0 client credentials flow."""
import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

import jwt_guard
import oauth
from conftest import SIGNING_KEY, public_pem

URL = "/api/auth/oauth/token"


@pytest.fixture
def secret(client):
    return oauth.create_client("stock-partner", "Stock partner", ["inventory:read", "inventory:update"])


def _ask(client, secret, **changes):
    form = {"grant_type": "client_credentials", **changes}
    return client.post(URL, data=form, auth=("stock-partner", secret))


def test_client_gets_a_token_limited_to_its_scopes(client, secret):
    response = _ask(client, secret, scope="inventory:read")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert (body["token_type"], body["expires_in"], body["scope"]) == ("Bearer", 900, "inventory:read")
    claims = jwt.decode(body["access_token"], public_pem(SIGNING_KEY), algorithms=["RS256"],
                        audience="msoa-api", issuer="auth-service")
    assert claims["sub"] == "stock-partner" and claims["scope"] == "inventory:read"
    assert "role" not in claims


def test_without_scope_the_client_gets_all_its_scopes(client, secret):
    assert _ask(client, secret).json()["scope"] == "inventory:read inventory:update"


def test_credentials_in_the_form_are_accepted(client, secret):
    form = {"grant_type": "client_credentials", "client_id": "stock-partner", "client_secret": secret}
    assert client.post(URL, data=form).status_code == 200


def test_scope_that_was_not_granted_is_refused(client, secret):
    response = _ask(client, secret, scope="inventory:read payments:read")
    assert response.status_code == 400 and response.json()["error"] == "invalid_scope"


def test_wrong_secret_and_unknown_client_get_the_same_answer(client, secret):
    wrong = _ask(client, "wrong")
    unknown = client.post(URL, data={"grant_type": "client_credentials"}, auth=("nobody", "x"))
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"] == "invalid_client"
    assert client.post(URL, data={"grant_type": "client_credentials"}).status_code == 401


def test_other_grant_types_are_refused(client, secret):
    response = _ask(client, secret, grant_type="password")
    assert response.status_code == 400 and response.json()["error"] == "unsupported_grant_type"


def test_only_a_hash_of_the_secret_is_stored(client, db, secret):
    assert secret not in str(db.execute("SELECT * FROM oauth_clients").fetchall())


def test_client_token_is_not_a_user_session(client, secret):
    headers = {"Authorization": f"Bearer {_ask(client, secret).json()['access_token']}"}
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    assert client.get("/api/auth/users", headers=headers).status_code == 403


def test_a_service_enforces_the_scope(client, secret):
    api = FastAPI()

    @api.get("/stock", dependencies=[Depends(jwt_guard.require_scope("inventory:read"))])
    def read():
        return "ok"

    @api.patch("/stock", dependencies=[Depends(jwt_guard.require_scope("inventory:update"))])
    def update():
        return "ok"

    service = TestClient(api)
    headers = {"Authorization": f"Bearer {_ask(client, secret, scope='inventory:read').json()['access_token']}"}
    assert service.get("/stock").status_code == 401
    assert service.get("/stock", headers=headers).status_code == 200
    assert service.patch("/stock", headers=headers).status_code == 403
