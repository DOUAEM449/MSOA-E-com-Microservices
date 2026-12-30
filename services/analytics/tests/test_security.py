"""Lab 9 (Q7): only an ADMIN reads the analytics."""

import datetime as dt
import sys
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import activity_routes  # noqa: E402
import analytics_service  # noqa: E402
import main  # noqa: E402

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(minutes=30, key=KEY, **claims):
    now = dt.datetime.now(dt.timezone.utc)
    payload = {"iss": "auth-service", "aud": "msoa-api", "sub": "u1",
               "iat": now - dt.timedelta(hours=1), "exp": now + dt.timedelta(minutes=minutes), **claims}
    return {"Authorization": "Bearer " + jwt.encode(payload, key, "RS256")}


@pytest.fixture
def client(monkeypatch, tmp_path):
    (tmp_path / "public.pem").write_bytes(KEY.public_key().public_bytes(
        ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setenv("JWT_PUBLIC_KEY_FILE", str(tmp_path / "public.pem"))
    monkeypatch.setattr(analytics_service, "get_summary", lambda: {"ok": True})
    monkeypatch.setattr(activity_routes, "get_activities", lambda limit, offset: [])
    return TestClient(main.app)  # without "with": no database, no Kafka


OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.mark.parametrize("path", ["/api/analytics/summary", "/activity"])
@pytest.mark.parametrize("headers, expected", [
    ({}, 401),
    ({"Authorization": "Bearer nonsense"}, 401),
    (token(minutes=-5, role="ADMIN"), 401),
    (token(key=OTHER_KEY, role="ADMIN"), 401),
    (token(role="CUSTOMER"), 403),
    (token(scope="payments:read"), 403),
    (token(role="ADMIN"), 200),
])
def test_reading_needs_an_admin(client, path, headers, expected):
    assert client.get(path, headers=headers).status_code == expected


def test_health_is_public(client):
    assert client.get("/health").status_code == 200
