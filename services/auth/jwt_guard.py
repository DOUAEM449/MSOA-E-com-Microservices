"""Lab 9: local validation of the JWTs signed by the Auth service.

This file is independent of the rest of Auth, so any FastAPI service can copy it.
It needs `pyjwt[crypto]` and JWT_PUBLIC_KEY_FILE (the PUBLIC key of Auth). It never
calls Auth: the signature is enough to trust the claims.

    @app.patch("/products/{id}/price", dependencies=[Depends(require_role("ADMIN"))])
    @app.get("/api/inventory/{id}", dependencies=[Depends(require_scope("inventory:read"))])
"""
import os
from pathlib import Path

import jwt
from fastapi import Depends, Header, HTTPException

ISSUER = "auth-service"
AUDIENCE = "msoa-api"
ALGORITHM = "RS256"  # fixed here: never read from the token, which the sender controls


def bearer_token(authorization: str | None) -> str:
    scheme, _, token = (authorization or "").strip().partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(401, "Missing or invalid token.", headers={"WWW-Authenticate": "Bearer"})
    return token.strip()


def decode(token: str) -> dict:
    """Check signature, issuer, audience and expiry. Raises jwt.InvalidTokenError."""
    return jwt.decode(
        token,
        Path(os.environ["JWT_PUBLIC_KEY_FILE"]).read_bytes(),
        algorithms=[ALGORITHM],
        issuer=ISSUER,
        audience=AUDIENCE,
        leeway=10,  # seconds of clock difference accepted between two servers
        options={"require": ["exp", "iat", "iss", "aud", "sub"]},
    )


def current_claims(authorization: str | None = Header(None)) -> dict:
    """401 when we do not know who is calling."""
    try:
        return decode(bearer_token(authorization))
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid or expired token.",
                            headers={"WWW-Authenticate": 'Bearer error="invalid_token"'})


def require_role(*roles: str):
    """403 when the user is known but does not have one of these roles."""
    def check(claims: dict = Depends(current_claims)) -> dict:
        if claims.get("role") not in roles:
            raise HTTPException(403, "Insufficient permissions.")
        return claims
    return check


def require_scope(scope: str):
    """403 when the external client was not granted this scope."""
    def check(claims: dict = Depends(current_claims)) -> dict:
        if scope not in claims.get("scope", "").split():
            raise HTTPException(403, "Insufficient scope.")
        return claims
    return check
