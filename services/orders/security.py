"""Lab 9 - Who may call Orders.

    user of the shop       JWT signed by Auth, with a role       port 8084
    Payments, Shipping     TLS client certificate (mTLS)         port 8444, see serve.py

Tokens are verified here with the PUBLIC key of Auth: no call to Auth, and a request
that bypasses the API Gateway is checked in the same way.
"""

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import jwt
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from fastapi import Header, HTTPException, Request

from schemas import OrderStatus

logger = logging.getLogger(__name__)

# Contract of the tokens of Auth (services/auth/jwt_guard.py).
ISSUER = "auth-service"
AUDIENCE = "msoa-api"
ALGORITHM = "RS256"  # fixed here, never read from the token
ROLES = {"CUSTOMER", "ADMIN"}

# What each internal service may do with an order, besides reading it.
SERVICE_STATUSES = {
    "payments": {OrderStatus.PAID},
    "shipping": {OrderStatus.SHIPPED, OrderStatus.DELIVERED},
}

DEFAULT_PUBLIC_KEY_FILE = (
    Path(__file__).resolve().parent.parent / "auth" / "secrets" / "jwt" / "public.pem"
)


def load_public_key():
    """Without the key the service does not start: it could not check anyone."""
    path = Path(os.getenv("JWT_PUBLIC_KEY_FILE") or DEFAULT_PUBLIC_KEY_FILE)
    if not path.is_file():
        raise RuntimeError(
            f"Public key of Auth not found: {path}. Set JWT_PUBLIC_KEY_FILE, "
            "or run: bash services/auth/make_secrets.sh"
        )
    return load_pem_public_key(path.read_bytes())


@dataclass(frozen=True)
class Caller:
    user_id: Optional[str] = None
    role: Optional[str] = None
    service: Optional[str] = None

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"

    def require_user(self, user_id: str) -> None:
        """A customer acts only for themself, an administrator for anyone."""
        if not self.is_admin and (self.role != "CUSTOMER" or self.user_id != user_id):
            raise _forbidden()

    def require_reader(self, order: dict) -> None:
        if self.service is None:
            self.require_user(order["userId"])

    def require_status_change(self, status: OrderStatus) -> None:
        if not self.is_admin and status not in SERVICE_STATUSES.get(self.service, ()):
            raise _forbidden()


def _forbidden() -> HTTPException:
    """403: we know who is calling, and the answer is no."""
    return HTTPException(403, "Insufficient permissions.")


def _unauthorized(message: str, challenge: str = "Bearer") -> HTTPException:
    """401: we do not know who is calling."""
    return HTTPException(401, message, headers={"WWW-Authenticate": challenge})


def current_caller(
    request: Request, authorization: Optional[str] = Header(None)
) -> Caller:
    names = getattr(request.state, "client_names", None)
    if names is not None:  # mTLS port: the certificate is the identity
        for name in names:
            if name in SERVICE_STATUSES:
                return Caller(service=name)
        logger.warning("Certificate not allowed to call Orders: %s", ", ".join(names))
        raise _forbidden()

    scheme, _, token = (authorization or "").strip().partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauthorized("Authentication required.")
    try:
        claims = jwt.decode(
            token.strip(),
            request.app.state.jwt_public_key,
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            leeway=10,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.InvalidTokenError as error:
        logger.warning("Token refused: %s", error)
        raise _unauthorized("Invalid or expired token.", 'Bearer error="invalid_token"')
    if claims.get("role") not in ROLES:  # for example an OAuth 2.0 partner
        raise _forbidden()
    return Caller(user_id=claims["sub"], role=claims["role"])
