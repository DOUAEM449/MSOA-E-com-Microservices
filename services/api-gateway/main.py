
"""
Lab 5 — API Gateway (single entry point).

The Gateway:
  1. [P3, Salma] logs request activity to Analytics.
  2. [P3, Imane] protects GET /activity with DesktopGuardMiddleware.
  3. [P1, Douae] identifies the logical service from the request path.
  4. [P2, Imane + Amal] resolves the service through the Registry.
  5. [P1, Youssef] forwards the request to the resolved service.
"""

import asyncio
from contextlib import asynccontextmanager
from typing import Dict, Optional

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

import config
import discovery
import proxy
import registry
import routes

from activity import ActivityMiddleware

ALL_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]


def create_app(
    services: Optional[Dict[str, str]] = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    timeout: Optional[float] = None,
) -> FastAPI:
    """
    services: optional service addresses, useful for tests.
    transport: allows tests to replace network calls with MockTransport.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Shared HTTP client for Gateway proxy and Analytics.
        app.state.http = httpx.AsyncClient(
            timeout=timeout if timeout is not None else config.UPSTREAM_TIMEOUT,
            transport=transport,
            follow_redirects=False,
            # Lab 9: a new connection for each request. A Kubernetes Service chooses a Pod per
            # connection: with reused ones, the Pods added by the HPA would receive nothing.
            limits=httpx.Limits(max_keepalive_connections=0),
        )

        # Track background activity requests.
        app.state.activity_tasks = set()

        try:
            yield
        finally:
            # Finish pending activity requests before closing HTTP client.
            if app.state.activity_tasks:
                await asyncio.gather(
                    *list(app.state.activity_tasks),
                    return_exceptions=True,
                )

            await app.state.http.aclose()

    app = FastAPI(
        title="API Gateway",
        version="1.0.0",
        lifespan=lifespan,
    )

    # Service addresses used by ActivityMiddleware.
    app.state.services = (
        dict(services)
        if services is not None
        else config.static_services()
    )

    # Dynamic in-memory Registry.
    app.state.registry = registry.Registry()

    # Preserve compatibility with tests that explicitly inject services.
    if services is not None:
        for name, address in services.items():
            app.state.registry.register(name, address)

    # ── Middlewares ─────────────────────────────────────────────

    # Starlette executes the last-added middleware first.
    app.add_middleware(ActivityMiddleware)

    # ── Gateway routes ──────────────────────────────────────────

    @app.get("/health")
    async def health():
        return {
            "status": "UP",
            "service": "api-gateway",
        }

    # Registry endpoints:
    # POST /registry/register
    # GET  /registry/services
    app.include_router(registry.router)

    # ── Catch-all routing ───────────────────────────────────────

    @app.api_route(
        "/{path:path}",
        methods=ALL_METHODS,
        include_in_schema=False,
    )
    async def gateway(request: Request, path: str):

        # 1. Identify the logical service from the request path.
        service_name = routes.match(request.url.path)

        if service_name is None:
            return JSONResponse(
                status_code=404,
                content={
                    "error": f"No route for {request.url.path}"
                },
            )

        # Lab 9: only the Gateway itself records activities, clients cannot invent them.
        if service_name == "analytics-service" and request.method != "GET":
            return JSONResponse(status_code=405, content={"error": "Method not allowed"}, headers={"Allow": "GET"})

        # 2. Resolve the current address through the Registry.
        base_url = discovery.resolve(
            service_name,
            request.app.state.registry.all(),
        )

        if base_url is None:
            return JSONResponse(
                status_code=503,
                content={
                    "error": f"{service_name} is not registered"
                },
            )

        # 3. Forward the request to the resolved service.
        # proxy.forward handles upstream connection errors and timeouts.
        return await proxy.forward(
            request,
            base_url,
            request.app.state.http,
        )

    return app


app = create_app()
