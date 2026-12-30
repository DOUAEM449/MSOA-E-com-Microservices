import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import Optional

import httpx
from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from inventory_client import GrpcInventoryGateway, RestInventoryGateway
import refunds
import saga
import tls
from outbox import OutboxRelay
from database import DATABASE_URL, create_pool, initialize_database
from schemas import CreateOrderInput, OrderStatus, UpdateStatusInput
from security import Caller, current_caller, load_public_key
from service import (
    cancel_order,
    create_order,
    get_order,
    get_orders,
    update_order_status,
)


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)


def create_app(
    database_url: Optional[str] = None,
    catalog_url: Optional[str] = None,
    inventory_url: Optional[str] = None,
    http_transport: Optional[httpx.AsyncBaseTransport] = None,
    inventory_transport: Optional[str] = None,
    inventory_grpc_address: Optional[str] = None,
) -> FastAPI:
    resolved_database_url = database_url or DATABASE_URL
    resolved_catalog_url = (catalog_url or os.getenv(
        "CATALOG_URL", "http://127.0.0.1:8082"
    )).rstrip("/")
    resolved_inventory_url = (inventory_url or os.getenv(
        "INVENTORY_URL", "http://127.0.0.1:8083"
    )).rstrip("/")
    # LAB 4: Orders -> Inventory uses gRPC by default; "rest" keeps the old calls.
    resolved_inventory_transport = (inventory_transport or os.getenv(
        "INVENTORY_TRANSPORT", "grpc"
    )).lower()
    if resolved_inventory_transport not in ("grpc", "rest"):
        raise RuntimeError("INVENTORY_TRANSPORT must be 'grpc' or 'rest'.")
    resolved_inventory_grpc_address = inventory_grpc_address or os.getenv(
        "INVENTORY_GRPC_ADDR", "127.0.0.1:50051"
    )

    # Lab 9: https with TLS_DIR (only the certificate of Orders may refund). Empty: the
    # refunds wait in the database.
    payments_url = os.getenv("PAYMENTS_REFUND_URL", "").rstrip("/")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.jwt_public_key = load_public_key()
        database = create_pool(resolved_database_url)
        try:
            initialize_database(database)
        except Exception:
            database.close()
            raise
        app.state.database = database
        app.state.catalog_url = resolved_catalog_url
        app.state.inventory_url = resolved_inventory_url
        app.state.http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(5.0, connect=2.0),
            limits=httpx.Limits(max_connections=100,
                                max_keepalive_connections=20),
            transport=http_transport,
        )
        if resolved_inventory_transport == "grpc":
            app.state.inventory = GrpcInventoryGateway(
                resolved_inventory_grpc_address,
                timeout=float(os.getenv("INVENTORY_GRPC_TIMEOUT", "2.0")),
            )
        else:
            app.state.inventory = RestInventoryGateway(
                app.state.http_client, resolved_inventory_url
            )
        logger.info("Orders -> Inventory transport: %s", resolved_inventory_transport)

        async def recover_sagas() -> None:
            while True:
                try:
                    await saga.recover(database, app.state.inventory)
                except Exception:
                    logger.exception("Saga recovery failed, will retry")
                await asyncio.sleep(30)

        async def send_refunds() -> None:
            verify = tls.client_context(os.environ["TLS_DIR"]) if payments_url.startswith("https") else True
            async with httpx.AsyncClient(timeout=5.0, verify=verify) as client:
                while True:
                    try:
                        await refunds.send_pending(database, client, payments_url)
                    except Exception:
                        logger.exception("Refunds not sent, will retry")
                    await asyncio.sleep(2)

        recovery = asyncio.create_task(recover_sagas())
        refund_sender = asyncio.create_task(send_refunds()) if payments_url else None
        relay = OutboxRelay(database)
        relay.start()
        try:
            yield
        finally:
            recovery.cancel()
            if refund_sender:
                refund_sender.cancel()
            relay.stop()
            await app.state.inventory.close()
            await app.state.http_client.aclose()
            database.close()

    application = FastAPI(
        title="Orders Service",
        description="Creates and manages customer orders.",
        version="3.0.0",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://localhost:5174",
            "http://localhost:5175",
            "http://127.0.0.1:5173",
            "http://127.0.0.1:5174",
            "http://127.0.0.1:5175",
        ],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        first_error = exc.errors()[0] if exc.errors() else {}
        location = ".".join(str(part) for part in first_error.get("loc", ()))
        message = first_error.get("msg", "Invalid request.")
        suffix = f" ({location})" if location else ""
        return JSONResponse(
            status_code=400,
            content={"message": f"Validation error{suffix}: {message}"},
        )

    @application.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        message = exc.detail if isinstance(
            exc.detail, str) else "Request failed."
        return JSONResponse(
            status_code=exc.status_code,
            content={"message": message},
            headers=exc.headers,
        )

    @application.exception_handler(Exception)
    async def unexpected_exception_handler(
        _request: Request, exc: Exception
    ) -> JSONResponse:
        logger.error(
            "Unhandled request error",
            exc_info=(type(exc), exc, exc.__traceback__),
        )
        return JSONResponse(
            status_code=500,
            content={"message": "An unexpected server error occurred."},
        )

    @application.get("/")
    async def health_check() -> dict:
        return {"service": "Orders Service", "status": "UP", "port": _configured_port()}

    @application.get("/health")
    async def health() -> dict:
        return {"status": "UP"}

    @application.get("/api/orders")
    async def list_orders(
        user_id: str = Query(alias="userId", min_length=1),
        caller: Caller = Depends(current_caller),
    ) -> list:
        caller.require_user(user_id.strip())
        return get_orders(application.state.database, user_id.strip())

    @application.get("/api/orders/{order_id}")
    async def read_order(order_id: str, caller: Caller = Depends(current_caller)) -> dict:
        order = get_order(application.state.database, order_id)
        caller.require_reader(order)
        return order

    @application.post("/api/orders", status_code=201)
    async def post_order(
        payload: CreateOrderInput, caller: Caller = Depends(current_caller)
    ) -> dict:
        caller.require_user(payload.user_id)
        return await create_order(
            application.state.database,
            application.state.http_client,
            application.state.catalog_url,
            application.state.inventory,
            payload,
        )

    @application.patch("/api/orders/{order_id}/status")
    async def patch_order_status(
        order_id: str,
        payload: UpdateStatusInput,
        caller: Caller = Depends(current_caller),
    ) -> dict:
        caller.require_status_change(OrderStatus(payload.status))
        return await update_order_status(
            application.state.database,
            application.state.inventory,
            order_id,
            OrderStatus(payload.status),
        )

    @application.post("/api/orders/{order_id}/cancel")
    async def post_cancel_order(
        order_id: str, caller: Caller = Depends(current_caller)
    ) -> dict:
        caller.require_user(get_order(application.state.database, order_id)["userId"])
        return await cancel_order(
            application.state.database,
            application.state.inventory,
            order_id,
        )

    return application


def _configured_port() -> int:
    try:
        port = int(os.getenv("PORT", "8084"))
    except ValueError as exc:
        raise RuntimeError(
            "PORT must be an integer between 1 and 65535.") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("PORT must be an integer between 1 and 65535.")
    return port


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=_configured_port(),
        reload=False,
    )
