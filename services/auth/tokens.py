"""Lab 9: creation of the signed JWTs. Only Auth holds the private key."""
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt

import jwt_guard

USER_TTL = timedelta(minutes=float(os.getenv("AUTH_JWT_TTL_MINUTES", "30")))
CLIENT_TTL = timedelta(minutes=15)


def _sign(subject: str, ttl: timedelta, **claims) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "iss": jwt_guard.ISSUER,
            "aud": jwt_guard.AUDIENCE,
            "sub": subject,
            "iat": now,
            "exp": now + ttl,
            "jti": str(uuid.uuid4()),
            **claims,
        },
        Path(os.environ["JWT_PRIVATE_KEY_FILE"]).read_bytes(),
        algorithm=jwt_guard.ALGORITHM,
    )


def user_token(user: dict) -> str:
    return _sign(user["id"], USER_TTL, role=user["role"])


def client_token(client_id: str, scopes: list[str]) -> str:
    return _sign(client_id, CLIENT_TTL, scope=" ".join(scopes))


def check_keys() -> None:
    """Refuse to start when the public key does not verify what we sign."""
    try:
        jwt_guard.decode(_sign("startup-check", CLIENT_TTL))
    except jwt.InvalidTokenError as error:
        raise RuntimeError("JWT_PRIVATE_KEY_FILE and JWT_PUBLIC_KEY_FILE are not a key pair") from error
