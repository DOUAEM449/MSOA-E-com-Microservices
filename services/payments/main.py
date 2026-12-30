import asyncio
import logging
import os
import ssl
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional, Union

import httpx
import psycopg
import uvicorn

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from database import database_url as configured_database_url
from database import open_pool
from schemas import PaymentCreate
from messaging import ShipmentRequestPublisher
import payments_service
from events import OutboxRelay
from security import (
    Caller,
    TokenVerifier,
    current_caller,
    forbidden,
    orders_service,
    reader_of_all_payments,
    shop_user,
)


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

logger = logging.getLogger(__name__)

SETTLE_INTERVAL_SECONDS = 15


async def _settle_periodically(application: FastAPI) -> None:
    """Every replica does this; a stale payment is taken by only one of them."""
    while True:
        await asyncio.sleep(SETTLE_INTERVAL_SECONDS)
        try:
            await payments_service.settle_stale_payments(
                application.state.pool,
                application.state.http_client,
                application.state.orders_url,
                application.state.shipment_publisher,
            )
        except Exception:
            logger.exception("Could not settle the stale payments, will try again")


def _orders_tls(orders_url: str) -> Union[ssl.SSLContext, bool]:
    """Lab 9 (mTLS): with https, prove to Orders that we are Payments and trust only our CA."""
    if not orders_url.startswith("https://"):
        return True
    tls = Path(os.environ["TLS_DIR"])
    context = ssl.create_default_context(cafile=str(tls / "ca.crt"))
    context.load_cert_chain(tls / "tls.crt", tls / "tls.key")
    return context


def create_app(
    database_url: Optional[str] = None,
    orders_url: Optional[str] = None,
    http_transport: Optional[httpx.AsyncBaseTransport] = None,
    shipment_publisher: Optional[ShipmentRequestPublisher] = None,
    publish_events: bool = True,
    token_verifier: Optional[TokenVerifier] = None,
) -> FastAPI:

    resolved_database_url = database_url or configured_database_url()

    resolved_orders_url = (
        orders_url
        or os.getenv("ORDERS_URL", "http://127.0.0.1:8084")
    ).rstrip("/")

    @asynccontextmanager
    async def lifespan(application: FastAPI):

        # Lab 9: the public key of Auth, read once.
        application.state.token_verifier = token_verifier or TokenVerifier.from_file()

        # Fails if PostgreSQL stays unreachable: Docker then restarts the service.
        application.state.pool = await asyncio.to_thread(
            open_pool, resolved_database_url
        )
        application.state.orders_url = resolved_orders_url

        application.state.http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(5.0, connect=2.0),
            limits=httpx.Limits(
                max_connections=100,
                max_keepalive_connections=20
            ),
            transport=http_transport,
            verify=_orders_tls(resolved_orders_url),
        )
        # Lab 4: RabbitMQ producer (connects lazily on the first payment).
        application.state.shipment_publisher = (
            shipment_publisher or ShipmentRequestPublisher()
        )
        settle_task = asyncio.create_task(_settle_periodically(application))
        # Lab 8: sends the events of payments_outbox to Kafka (off in the tests).
        relay = OutboxRelay(application.state.pool) if publish_events else None
        if relay:
            relay.start()
        try:
            yield

        finally:
            settle_task.cancel()
            await asyncio.gather(settle_task, return_exceptions=True)
            if relay:
                await asyncio.to_thread(relay.stop)
            await application.state.http_client.aclose()
            application.state.shipment_publisher.close()
            await asyncio.to_thread(application.state.pool.close)

    application = FastAPI(
        title="Payments Service",
        description="Processes payments for customer orders.",
        version="3.0.0",
        lifespan=lifespan,
    )

    # CORS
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

    # Validation error handler
    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request,
        exc: RequestValidationError
    ) -> JSONResponse:

        first = exc.errors()[0] if exc.errors() else {}

        field = ".".join(
            str(part)
            for part in first.get("loc", ())
            if part != "body"
        )

        message = first.get("msg", "Invalid request")

        return JSONResponse(
            status_code=400,
            content={
                "message": (
                    f"{field}: {message}"
                    if field
                    else message
                )
            },
        )

    # HTTP error handler
    @application.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        _request: Request,
        exc: StarletteHTTPException
    ) -> JSONResponse:

        message = (
            exc.detail
            if isinstance(exc.detail, str)
            else "Request failed"
        )

        return JSONResponse(
            status_code=exc.status_code,
            content={"message": message},
            headers=exc.headers,
        )

    # Database unreachable: refuse the request rather than answer without
    # knowing whether the order is already paid (consistency before availability).
    @application.exception_handler(psycopg.OperationalError)
    async def database_exception_handler(
        _request: Request,
        exc: psycopg.OperationalError
    ) -> JSONResponse:

        logger.error("Database error: %s", exc)

        return JSONResponse(
            status_code=503,
            content={"message": "Payments database is unavailable"},
        )

    # Generic error handler
    @application.exception_handler(Exception)
    async def generic_exception_handler(
        _request: Request,
        exc: Exception
    ) -> JSONResponse:

        logger.error(
            "Unhandled request error",
            exc_info=(type(exc), exc, exc.__traceback__),
        )

        return JSONResponse(
            status_code=500,
            content={"message": "Internal server error"},
        )

    # Routes
    @application.get("/")
    async def root() -> dict:
        return {
            "service": "Payments Service",
            "status": "UP",
            "port": _configured_port(),
        }

    @application.get("/health")
    async def health() -> dict:
        return {"status": "UP"}

    # Lab 9: every route below names who may call it.
    @application.get("/api/payments")
    def list_payments(_caller: Caller = Depends(reader_of_all_payments)) -> list:
        return payments_service.list_payments(application.state.pool)

    @application.get("/api/payments/order/{order_id}")
    def get_payment_by_order(
        order_id: str,
        caller: Caller = Depends(current_caller),
    ):

        if not (caller.reads_all_payments or caller.is_user):
            raise forbidden("This token does not give access to payments")

        payment, owner_id = payments_service.get_payment_and_owner(
            application.state.pool,
            order_id,
        )

        if not payment:
            return JSONResponse(
                status_code=404,
                content={
                    "message": (
                        f"No payment found for order {order_id}"
                    )
                },
            )

        if not caller.reads_all_payments and caller.subject != owner_id:
            raise forbidden("This payment belongs to another customer")

        return payment

    @application.post("/api/payments", status_code=201)
    async def create_payment(
        body: PaymentCreate,
        caller: Caller = Depends(shop_user),
    ) -> dict:

        if not body.orderId or not body.orderId.strip():
            return JSONResponse(
                status_code=400,
                content={"message": "orderId is required"},
            )

        if not body.method or not body.method.strip():
            return JSONResponse(
                status_code=400,
                content={"message": "method is required"},
            )

        payment, error = await payments_service.create_payment(
            application.state.pool,
            application.state.http_client,
            application.state.orders_url,
            body.orderId.strip(),
            body.method.strip(),
            caller.subject,
            application.state.shipment_publisher,
        )

        if error:
            status_code, detail = error

            return JSONResponse(
                status_code=status_code,
                content=detail,
            )

        return payment

    @application.post(
        "/api/payments/order/{order_id}/refund",
        dependencies=[Depends(orders_service)],
    )
    async def refund_payment(order_id: str) -> dict:

        payment, error = await payments_service.refund_payment(
            application.state.pool,
            application.state.http_client,
            application.state.orders_url,
            order_id,
        )

        if error:
            status_code, detail = error

            return JSONResponse(
                status_code=status_code,
                content=detail,
            )

        return payment

    return application


def _configured_port() -> int:
    try:
        port = int(os.getenv("PORT", "8085"))

    except ValueError as exc:
        raise RuntimeError(
            "PORT must be an integer between 1 and 65535."
        ) from exc

    if not 1 <= port <= 65535:
        raise RuntimeError(
            "PORT must be an integer between 1 and 65535."
        )

    return port


app = create_app()


if __name__ == "__main__":

    print("[payments] Starting on port 8085...")

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=_configured_port(),
        reload=False,
    )
