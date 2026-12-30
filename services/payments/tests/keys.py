"""A key pair for the tests, and the tokens signed with it, like those of Auth."""

from datetime import datetime, timedelta, timezone

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from security import ALGORITHM, AUDIENCE, ISSUER, TokenVerifier


def new_key_pair() -> tuple:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private, public


PRIVATE_KEY, PUBLIC_KEY = new_key_pair()
VERIFIER = TokenVerifier(PUBLIC_KEY)


def sign_token(private_key: bytes, subject: str, ttl: int = 900, **claims) -> str:
    """ttl in seconds; negative for an expired token."""
    now = datetime.now(timezone.utc)
    contract = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": subject,
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
    }
    return jwt.encode({**contract, **claims}, private_key, algorithm=ALGORITHM)


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def user(subject: str = "user-1", role: str = "CUSTOMER", **options) -> dict:
    """The headers of a user of the shop."""
    return bearer(sign_token(PRIVATE_KEY, subject, role=role, **options))


def partner(scope: str, subject: str = "accounting-partner") -> dict:
    """The headers of an external partner."""
    return bearer(sign_token(PRIVATE_KEY, subject, scope=scope))


# Owner of ORDER_PENDING and administrator: the tests of the business rules use
# it everywhere, the access rules are tested in test_security.py.
OWNER_AND_ADMIN = user("user-1", "ADMIN")
