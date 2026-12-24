"""
Lab 9 - Development stand-in for the Auth microservice. Not deployed.

Payments only needs tokens that respect the contract (security.py). Until Auth
issues them, this tool signs them with certs/jwt_private.pem:

    # a token for a user of the shop
    python tools/dev_auth.py token --sub user-1 --role CUSTOMER

    # OAuth 2.0 authorization server for the external accountant (Q12)
    python tools/dev_auth.py serve        # http://127.0.0.1:8091
    curl -u accounting-partner:$SECRET -d grant_type=client_credentials \\
         http://127.0.0.1:8091/api/auth/oauth/token

The secret of the partner comes from ACCOUNTING_CLIENT_SECRET. If it is not set,
a random one is printed at startup.
"""

import argparse
import base64
import binascii
import hmac
import os
import secrets
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import parse_qs, unquote

import jwt
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from security import ALGORITHM, AUDIENCE, ISSUER, READ_SCOPE

PRIVATE_KEY_FILE = Path(__file__).resolve().parents[1] / "certs" / "jwt_private.pem"
USER_TTL_SECONDS = 3600
PARTNER_TTL_SECONDS = 900
ACCOUNTING_CLIENT = "accounting-partner"


def sign_token(
    private_key: bytes,
    subject: str,
    ttl: int = USER_TTL_SECONDS,
    role: Optional[str] = None,
    scope: Optional[str] = None,
    **other_claims,
) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": subject,
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
        "jti": str(uuid.uuid4()),
        **({"role": role} if role else {}),
        **({"scope": scope} if scope else {}),
        **other_claims,
    }
    return jwt.encode(claims, private_key, algorithm=ALGORITHM)


def _basic_credentials(request: Request) -> Tuple[str, str]:
    scheme, _, encoded = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "basic":
        return "", ""
    try:
        decoded = base64.b64decode(encoded, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return "", ""
    client_id, _, secret = decoded.partition(":")
    return unquote(client_id), unquote(secret)


def _oauth_error(status: int, error: str, headers: Optional[dict] = None) -> JSONResponse:
    return JSONResponse({"error": error}, status_code=status, headers=headers)


def create_auth_server(private_key: bytes, clients: dict) -> FastAPI:
    """clients: {client_id: {"secret": ..., "scopes": {...}}}"""
    application = FastAPI(title="Development authorization server")

    @application.post("/api/auth/oauth/token")
    async def token(request: Request) -> JSONResponse:
        """Client credentials grant (RFC 6749, section 4.4)."""
        client_id, secret = _basic_credentials(request)
        client = clients.get(client_id)
        expected = client["secret"] if client else secrets.token_urlsafe()
        same_secret = hmac.compare_digest(secret.encode(), expected.encode())
        if client is None or not same_secret:
            return _oauth_error(
                401, "invalid_client", {"WWW-Authenticate": 'Basic realm="msoa-auth"'}
            )

        form = parse_qs((await request.body()).decode("utf-8", "replace"))
        if form.get("grant_type") != ["client_credentials"]:
            return _oauth_error(400, "unsupported_grant_type")

        requested = set(form.get("scope", [""])[0].split()) or client["scopes"]
        if not requested <= client["scopes"]:
            return _oauth_error(400, "invalid_scope")

        scope = " ".join(sorted(requested))
        access_token = sign_token(
            private_key, client_id, ttl=PARTNER_TTL_SECONDS, scope=scope
        )
        return JSONResponse(
            {
                "access_token": access_token,
                "token_type": "Bearer",
                "expires_in": PARTNER_TTL_SECONDS,
                "scope": scope,
            },
            headers={"Cache-Control": "no-store"},
        )

    return application


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8091)
    one = commands.add_parser("token")
    one.add_argument("--sub", required=True)
    one.add_argument("--role", choices=["CUSTOMER", "ADMIN"])
    one.add_argument("--scope")
    one.add_argument("--ttl", type=int, default=USER_TTL_SECONDS, help="seconds; negative = expired")
    args = parser.parse_args()

    if not PRIVATE_KEY_FILE.is_file():
        raise SystemExit("Run first: python tools/generate_certs.py")
    private_key = PRIVATE_KEY_FILE.read_bytes()

    if args.command == "token":
        print(sign_token(private_key, args.sub, args.ttl, args.role, args.scope))
        return

    import uvicorn

    secret = os.getenv("ACCOUNTING_CLIENT_SECRET")
    if not secret:
        secret = secrets.token_urlsafe(32)
        print(f"ACCOUNTING_CLIENT_SECRET={secret}")
    clients = {ACCOUNTING_CLIENT: {"secret": secret, "scopes": {READ_SCOPE}}}
    uvicorn.run(create_auth_server(private_key, clients), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
