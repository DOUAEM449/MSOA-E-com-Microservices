"""Lab 9: OAuth 2.0 Client Credentials flow, for external systems without an end user."""
import hashlib
import hmac
import secrets

from fastapi import APIRouter, Depends, Form
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

import tokens
from database import transaction

router = APIRouter(prefix="/api/auth/oauth", tags=["OAuth 2.0"])

SCOPES = {
    "payments:read",                          # external accountant
    "inventory:read", "inventory:update",     # stock management system
    "catalog:create", "catalog:update",       # suppliers, on their own products only
}


def _hash(secret: str) -> str:
    # SHA-256 is enough here: the secret is 256 random bits, not a human password.
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def create_client(client_id: str, name: str, scopes: list[str]) -> str:
    """Register a partner and return its secret, which cannot be read again later."""
    unknown = set(scopes) - SCOPES
    if unknown or not scopes:
        raise ValueError(f"Unknown or missing scopes: {sorted(unknown)}")
    secret = secrets.token_urlsafe(32)
    with transaction() as conn:
        conn.execute(
            "INSERT INTO oauth_clients (client_id, name, secret_hash, scopes) VALUES (%s, %s, %s, %s)",
            (client_id, name, _hash(secret), scopes),
        )
    return secret


def _error(status: int, code: str, message: str) -> JSONResponse:
    # "error" is the field defined by OAuth 2.0; "message" is our own API contract.
    headers = {"WWW-Authenticate": "Basic"} if status == 401 else None
    return JSONResponse({"error": code, "message": message}, status_code=status, headers=headers)


@router.post("/token", summary="Exchange client credentials for an access token")
def token(
    grant_type: str = Form(""),
    scope: str = Form(""),
    client_id: str = Form(""),
    client_secret: str = Form(""),
    basic: HTTPBasicCredentials | None = Depends(HTTPBasic(auto_error=False)),
):
    if grant_type != "client_credentials":
        return _error(400, "unsupported_grant_type", "Only client_credentials is supported.")
    if basic:
        client_id, client_secret = basic.username, basic.password

    with transaction() as conn:
        client = conn.execute(
            "SELECT secret_hash, scopes FROM oauth_clients WHERE client_id = %s", (client_id,)
        ).fetchone()
    if not client or not hmac.compare_digest(client["secret_hash"], _hash(client_secret)):
        return _error(401, "invalid_client", "Invalid client credentials.")

    requested = scope.split() or client["scopes"]
    if not set(requested) <= set(client["scopes"]):
        return _error(400, "invalid_scope", "A requested scope was not granted to this client.")

    return JSONResponse(
        {
            "access_token": tokens.client_token(client_id, requested),
            "token_type": "Bearer",
            "expires_in": int(tokens.CLIENT_TTL.total_seconds()),
            "scope": " ".join(requested),
        },
        headers={"Cache-Control": "no-store"},
    )
