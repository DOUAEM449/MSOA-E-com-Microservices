"""In-memory service addresses and the Gateway's registration endpoints."""

import os
import secrets
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/registry", tags=["Service Registry"])


class Registry:
    def __init__(self) -> None:
        self._services: dict[str, str] = {}

    def register(self, name: str, address: str) -> None:
        self._services[name] = address

    def resolve(self, name: str) -> str | None:
        return self._services.get(name)

    def all(self) -> dict[str, str]:
        return self._services.copy()


def _is_http_url(address: str) -> bool:
    if any(character.isspace() or ord(character) < 32 for character in address):
        return False
    try:
        url = urlsplit(address)
        port = url.port
        return url.scheme in {"http", "https"} and bool(url.hostname) and port != 0
    except ValueError:
        return False


@router.post("/register")
async def register_service(request: Request, body: object = Body(default=None)):
    # Lab 9: whoever registers an address receives the JWTs sent to that service.
    expected = os.getenv("REGISTRY_TOKEN", "")
    received = request.headers.get("x-registry-token", "")
    if expected and not secrets.compare_digest(received.encode(), expected.encode()):
        return JSONResponse(status_code=403, content={"error": "A valid X-Registry-Token is required"})
    if not isinstance(body, dict):
        body = {}
    name = body.get("name")
    address = body.get("address")
    if (
        not isinstance(name, str)
        or not name.strip()
        or address is None
        or (isinstance(address, str) and not address.strip())
    ):
        return JSONResponse(status_code=400, content={"error": "Service name and address are required"})
    if not isinstance(address, str) or not _is_http_url(address):
        return JSONResponse(status_code=400, content={"error": "address must be an http(s) URL"})

    name = name.strip()
    request.app.state.registry.register(name, address)
    return {"message": "Service registered successfully", "name": name, "address": address}


@router.get("/services")
async def list_services(request: Request) -> dict[str, str]:
    return request.app.state.registry.all()
