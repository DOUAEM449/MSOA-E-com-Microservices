"""
Lab 5 — Forwarding a request to a backend service (Problem 1, 5b / 5c).

Owner: Youssef (5c, HTTP transparency).

The gateway behaves as a transparent reverse proxy:
  - same method, path, query string and body;
  - same end-to-end headers (Authorization, Content-Type, Accept, ...);
  - hop-by-hop headers (RFC 9110 §7.6.1) are dropped in both directions,
    because they describe one connection, not the message;
  - X-Forwarded-For / -Proto / -Host tell the service who the real client is;
  - the service's status code, headers and body are returned unchanged.

When the service itself cannot answer, the gateway answers instead:
  - connection refused / network error -> 502 Bad Gateway
  - no answer within the timeout       -> 504 Gateway Timeout
Errors created by the gateway use the same shape as its 404 / 503: {"error": "..."}.
"""

import logging
from typing import List, Tuple

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse, Response

logger = logging.getLogger("uvicorn.error")

# RFC 9110 §7.6.1: connection-specific headers, never forwarded by a proxy.
HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}

# Recomputed by httpx / Starlette for the new message.
_REQUEST_SKIP = HOP_BY_HOP | {"host", "content-length"}
# httpx already decoded the body, so the original encoding/length no longer apply.
_RESPONSE_SKIP = HOP_BY_HOP | {"content-length", "content-encoding"}


def _connection_tokens(values) -> set:
    """Headers named in `Connection: a, b` are hop-by-hop for this message too."""
    return {token.strip().lower() for value in values for token in value.split(",") if token.strip()}


def forwarded_headers(request: Request) -> List[Tuple[str, str]]:
    """End-to-end request headers + X-Forwarded-For / -Proto / -Host."""
    skip = _REQUEST_SKIP | _connection_tokens(request.headers.getlist("connection")) | {
        "x-forwarded-for", "x-forwarded-proto", "x-forwarded-host"
    }
    headers = [(name, value) for name, value in request.headers.items() if name.lower() not in skip]

    client_ip = request.client.host if request.client else "unknown"
    previous = request.headers.get("x-forwarded-for")
    headers.append(("X-Forwarded-For", f"{previous}, {client_ip}" if previous else client_ip))
    headers.append(("X-Forwarded-Proto", request.headers.get("x-forwarded-proto", request.url.scheme)))
    original_host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    if original_host:
        headers.append(("X-Forwarded-Host", original_host))
    return headers


async def forward(request: Request, base_url: str, client: httpx.AsyncClient) -> Response:
    """Send the same method, path, query, headers and body to base_url and return its answer."""
    url = base_url + request.url.path
    if request.url.query:
        url += "?" + request.url.query

    try:
        upstream = await client.request(
            request.method,
            url,
            headers=forwarded_headers(request),
            content=await request.body(),
        )
    except httpx.TimeoutException:
        logger.warning("Gateway: %s %s timed out", request.method, url)
        return JSONResponse(status_code=504, content={"error": f"Upstream service at {base_url} timed out"})
    except httpx.RequestError as error:  # connection refused, DNS, reset, ...
        logger.warning("Gateway: %s %s failed: %s", request.method, url, type(error).__name__)
        return JSONResponse(status_code=502, content={"error": f"Upstream service at {base_url} is unreachable"})

    skip = _RESPONSE_SKIP | _connection_tokens(upstream.headers.get_list("connection"))
    response = Response(content=upstream.content, status_code=upstream.status_code)
    for name, value in upstream.headers.multi_items():
        if name.lower() not in skip:
            response.headers.append(name, value)
    return response
