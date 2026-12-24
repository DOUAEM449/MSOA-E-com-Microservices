"""A key pair for the tests, and the tokens signed with it."""

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from dev_auth import sign_token
from security import TokenVerifier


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
