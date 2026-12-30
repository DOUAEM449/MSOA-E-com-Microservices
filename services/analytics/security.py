"""Lab 9: only an ADMIN may read the analytics (events of all customers, IP addresses).

The JWT is verified here with the PUBLIC key of Auth, without calling Auth.
"""

import os
from pathlib import Path

import jwt
from fastapi import Header, HTTPException

DEFAULT_PUBLIC_KEY_FILE = (
    Path(__file__).resolve().parent.parent / "auth" / "secrets" / "jwt" / "public.pem"
)


def public_key() -> bytes:
    path = Path(os.getenv("JWT_PUBLIC_KEY_FILE") or DEFAULT_PUBLIC_KEY_FILE)
    if not path.is_file():
        raise RuntimeError(
            f"Public key of Auth not found: {path}. Set JWT_PUBLIC_KEY_FILE, "
            "or run: bash services/auth/make_secrets.sh"
        )
    return path.read_bytes()


def require_admin(authorization: str | None = Header(None)) -> dict:
    scheme, _, token = (authorization or "").strip().partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(401, "Authentication required.", headers={"WWW-Authenticate": "Bearer"})
    try:
        claims = jwt.decode(
            token.strip(), public_key(), algorithms=["RS256"], issuer="auth-service",
            audience="msoa-api", leeway=10,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid or expired token.",
                            headers={"WWW-Authenticate": 'Bearer error="invalid_token"'})
    if claims.get("role") != "ADMIN":
        raise HTTPException(403, "Insufficient permissions.")
    return claims
