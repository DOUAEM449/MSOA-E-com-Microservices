"""Lab 9: local validation of the JWTs signed by the Auth service.

Same contract as the Auth service (jwt_guard.py, Youssef): RS256, issuer "auth-service",
audience "msoa-api". Only the PUBLIC key is needed; Auth is never called.
"""
import os
from pathlib import Path

import jwt
from fastapi import Header, HTTPException

ISSUER = "auth-service"
AUDIENCE = "msoa-api"
ALGORITHM = "RS256"  # fixed here, never read from the token


def _claims(authorization):
    scheme, _, token = (authorization or "").strip().partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(401, "Missing or invalid token.", headers={"WWW-Authenticate": "Bearer"})
    try:
        public_key = Path(os.environ["JWT_PUBLIC_KEY_FILE"]).read_bytes()
    except (KeyError, OSError):
        # fail closed: without the key nobody gets in
        raise HTTPException(503, "Token validation is not configured.")
    try:
        return jwt.decode(
            token.strip(), public_key, algorithms=[ALGORITHM], issuer=ISSUER,
            audience=AUDIENCE, leeway=10,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid or expired token.",
                            headers={"WWW-Authenticate": 'Bearer error="invalid_token"'})


def require_access(scope=None):
    """Allow an ADMIN user, or a partner holding `scope` (when one is given)."""
    def check(authorization: str | None = Header(None)) -> dict:
        claims = _claims(authorization)
        if claims.get("role") == "ADMIN":
            return claims
        if scope and scope in claims.get("scope", "").split():
            return claims
        raise HTTPException(403, "Insufficient permissions.")
    return check
