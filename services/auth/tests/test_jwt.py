"""Lab 9, problem 2: signed JWT and access rules."""
import time

import jwt
import pytest

import tokens
from conftest import SIGNING_KEY, new_private_key, private_pem, public_pem

DEMO = {"email": "demo@msoa.shop", "password": "demo123"}


def _login(client):
    return client.post("/api/auth/login", json=DEMO).json()["token"]


def _get(client, path, token):
    return client.get(path, headers={"Authorization": f"Bearer {token}"})


def _claims(**changes):
    now = int(time.time())
    claims = {"iss": "auth-service", "aud": "msoa-api", "sub": "user-1", "role": "ADMIN",
              "iat": now, "exp": now + 600, "jti": "t"}
    claims.update(changes)
    return {name: value for name, value in claims.items() if value is not None}


def _sign(claims, key=SIGNING_KEY):
    return jwt.encode(claims, private_pem(key), algorithm="RS256")


def _make_admin(db):
    db.execute("UPDATE users SET role = 'ADMIN' WHERE id = 'user-1'")


def test_login_returns_a_jwt_that_the_public_key_verifies(client):
    token = _login(client)
    assert jwt.get_unverified_header(token)["alg"] == "RS256"
    claims = jwt.decode(token, public_pem(SIGNING_KEY), algorithms=["RS256"],
                        audience="msoa-api", issuer="auth-service")
    assert claims["sub"] == "user-1" and claims["role"] == "CUSTOMER"
    assert claims["exp"] - claims["iat"] == 30 * 60


def test_jwt_contains_no_personal_data(client):
    claims = jwt.decode(_login(client), options={"verify_signature": False})
    assert set(claims) == {"iss", "aud", "sub", "role", "iat", "exp", "jti"}


def test_two_logins_in_the_same_second_give_two_sessions(client, db):
    assert _login(client) != _login(client)
    assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 2


def test_me_rejects_a_signed_token_that_was_logged_out(client):
    token = _login(client)
    assert _get(client, "/api/auth/me", token).status_code == 200
    client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert _get(client, "/api/auth/me", token).status_code == 401


def test_token_in_the_url_is_ignored(client):
    assert client.get(f"/api/auth/me?token={_login(client)}").status_code == 401


# ---- Q7: the four cases, on GET /api/auth/users (ADMIN only) ----

def test_users_without_token_is_401(client):
    response = client.get("/api/auth/users")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert set(response.json()) == {"message"}


BAD_TOKENS = {
    "garbage": lambda: "not-a-jwt",
    "expired": lambda: _sign(_claims(iat=int(time.time()) - 7200, exp=int(time.time()) - 3600)),
    "other key": lambda: _sign(_claims(), new_private_key()),
    "wrong issuer": lambda: _sign(_claims(iss="someone-else")),
    "wrong audience": lambda: _sign(_claims(aud="another-api")),
    "no expiry": lambda: _sign(_claims(exp=None)),
    "alg none": lambda: jwt.encode(_claims(), None, algorithm="none"),
}


@pytest.mark.parametrize("name", BAD_TOKENS)
def test_users_with_invalid_token_is_401(client, name):
    assert _get(client, "/api/auth/users", BAD_TOKENS[name]()).status_code == 401


def test_users_with_edited_role_is_401(client):
    header, _, signature = _login(client).split(".")
    forged_payload = _sign(_claims()).split(".")[1]
    assert _get(client, "/api/auth/users", f"{header}.{forged_payload}.{signature}").status_code == 401


def test_users_as_customer_is_403(client):
    response = _get(client, "/api/auth/users", _login(client))
    assert response.status_code == 403
    assert set(response.json()) == {"message"}


def test_users_as_admin_is_200_without_password_hashes(client, db):
    _make_admin(db)
    response = _get(client, "/api/auth/users", _login(client))
    assert response.status_code == 200
    assert response.json() == [{"id": "user-1", "name": "Demo Customer", "email": DEMO["email"], "role": "ADMIN"}]


def test_startup_refuses_a_public_key_of_another_pair(tmp_path, monkeypatch):
    other = tmp_path / "public.pem"
    other.write_bytes(public_pem(new_private_key()))
    monkeypatch.setenv("JWT_PUBLIC_KEY_FILE", str(other))
    with pytest.raises(RuntimeError, match="key pair"):
        tokens.check_keys()


def test_logout_stays_idempotent_with_a_malformed_header(client):
    response = client.post("/api/auth/logout", headers={"Authorization": "garbage"})
    assert response.status_code == 200 and response.json() == {"success": True}
