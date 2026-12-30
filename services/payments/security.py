"""
Lab 9 - Who may call Payments.

Three kinds of callers, three proofs of identity:

    user of the shop    JWT signed by Auth, with a role     (Problem 2)
    external partner    JWT signed by Auth, with scopes     (Problem 4, OAuth 2.0)
    Orders service      TLS client certificate              (Problem 3, mTLS)

Tokens are verified here, with the public key of Auth: no call to Auth, and a
request that bypasses the API Gateway is checked in the same way.
"""

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import FrozenSet, Optional

import jwt
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

logger = logging.getLogger(__name__)

# Contract of the tokens signed by Auth (services/auth/jwt_guard.py).
ISSUER = "auth-service"
AUDIENCE = "msoa-api"
# Fixed here and never read from the token, or an attacker could choose "none",
# or HS256 with the public key as the secret.
ALGORITHM = "RS256"
CLOCK_SKEW_SECONDS = 10

USER_ROLES = {"CUSTOMER", "ADMIN"}
READ_SCOPE = "payments:read"
REFUND_CLIENT = "orders"

# In the repository. Containers set JWT_PUBLIC_KEY_FILE.
DEFAULT_PUBLIC_KEY_FILE = (
    Path(__file__).resolve().parents[1] / "auth" / "secrets" / "jwt" / "public.pem"
)


@dataclass(frozen=True)
class Caller:
    subject: str
    role: Optional[str]
    scopes: FrozenSet[str]

    @property
    def is_user(self) -> bool:
        return self.role in USER_ROLES

    @property
    def reads_all_payments(self) -> bool:
        return self.role == "ADMIN" or READ_SCOPE in self.scopes


def _unauthorized(message: str, error: str = "") -> HTTPException:
    """401: we do not know who is calling."""
    challenge = f'Bearer error="{error}"' if error else "Bearer"
    return HTTPException(401, message, headers={"WWW-Authenticate": challenge})


def forbidden(message: str) -> HTTPException:
    """403: we know who is calling, and the answer is no."""
    return HTTPException(403, message)


class TokenVerifier:
    def __init__(self, public_key_pem: bytes) -> None:
        self._key = load_pem_public_key(public_key_pem)

    @classmethod
    def from_file(cls) -> "TokenVerifier":
        """Without the key, the service must not start: it could not check anyone."""
        path = Path(os.getenv("JWT_PUBLIC_KEY_FILE") or DEFAULT_PUBLIC_KEY_FILE)
        if not path.is_file():
            raise RuntimeError(
                f"Public key of Auth not found: {path}. Set JWT_PUBLIC_KEY_FILE, "
                "or run: bash services/auth/make_secrets.sh"
            )
        return cls(path.read_bytes())

    def verify(self, token: str) -> Caller:
        try:
            claims = jwt.decode(
                token,
                self._key,
                algorithms=[ALGORITHM],
                issuer=ISSUER,
                audience=AUDIENCE,
                leeway=CLOCK_SKEW_SECONDS,
                options={"require": ["iss", "aud", "sub", "iat", "exp"]},
            )
        except jwt.ExpiredSignatureError:
            raise _unauthorized("Token has expired", "invalid_token")
        except jwt.InvalidTokenError as exc:
            # The reason goes to the log: it would help an attacker.
            logger.warning("Token refused: %s", exc)
            raise _unauthorized("Invalid token", "invalid_token")

        role, scope = claims.get("role"), claims.get("scope")
        return Caller(
            subject=claims["sub"],
            role=role if isinstance(role, str) else None,
            scopes=frozenset(scope.split()) if isinstance(scope, str) else frozenset(),
        )


# -- FastAPI dependencies ----------------------------------------------------

_bearer = HTTPBearer(auto_error=False, description="JWT returned by Auth")


async def current_caller(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> Caller:
    """Any valid token. The endpoint then decides what its owner may do."""
    if credentials is None:
        raise _unauthorized("Authentication required")
    return request.app.state.token_verifier.verify(credentials.credentials)


async def reader_of_all_payments(caller: Caller = Depends(current_caller)) -> Caller:
    if not caller.reads_all_payments:
        raise forbidden(f"Administrators or the scope {READ_SCOPE} only")
    return caller


async def shop_user(caller: Caller = Depends(current_caller)) -> Caller:
    """A person with an account, not a partner's software."""
    if not caller.is_user:
        raise forbidden("Users of the shop only")
    return caller


async def orders_service(request: Request) -> None:
    """
    Orders, identified by its TLS certificate (see mtls_server.py).

    A certificate signed by our CA is not enough: Shipping has one too, and must
    not be able to refund. On the HTTP port there is no certificate, so this
    always refuses.
    """
    names = getattr(request.state, "client_names", ())
    if REFUND_CLIENT not in names:
        logger.warning("Refund refused to %s", ", ".join(names) or "a caller without certificate")
        raise forbidden("Only the Orders service may refund a payment")
