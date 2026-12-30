
"""gRPC server of the Inventory service."""

import logging
import os
from concurrent import futures
from pathlib import Path
from typing import Optional

import grpc
import psycopg

import database
import inventory_pb2
import inventory_pb2_grpc
import stock_logic

logger = logging.getLogger("uvicorn.error")

DEFAULT_GRPC_PORT = 50051


class _RpcError(Exception):
    def __init__(self, code: grpc.StatusCode, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _parse_product_id(raw: str) -> int:
    try:
        product_id = int(str(raw).strip())
    except ValueError:
        raise _RpcError(
            grpc.StatusCode.INVALID_ARGUMENT,
            f"Invalid productId: {raw!r}",
        )

    if product_id <= 0:
        raise _RpcError(
            grpc.StatusCode.INVALID_ARGUMENT,
            f"Invalid productId: {raw!r}",
        )

    return product_id


def _parse_quantity(quantity: int) -> int:
    if quantity <= 0:
        raise _RpcError(
            grpc.StatusCode.INVALID_ARGUMENT,
            "quantity must be greater than 0",
        )

    return quantity


def _quantities(items):
    if not items:
        raise _RpcError(
            grpc.StatusCode.INVALID_ARGUMENT,
            "items must not be empty",
        )

    return stock_logic.aggregate(
        (
            _parse_product_id(item.productId),
            _parse_quantity(item.quantity),
        )
        for item in items
    )


def check_availability(
    product_id_raw: str,
    quantity: int,
) -> inventory_pb2.AvailabilityResponse:

    product_id = _parse_product_id(product_id_raw)
    quantity = _parse_quantity(quantity)

    try:
        stock = stock_logic.get_stock(product_id)
    except stock_logic.ProductNotFound as error:
        raise _RpcError(
            grpc.StatusCode.NOT_FOUND,
            error.message,
        )

    return inventory_pb2.AvailabilityResponse(
        available=stock >= quantity,
        availableQuantity=stock,
    )


def reserve_stock(items, order_id: str = "") -> inventory_pb2.StockResponse:
    try:
        stock_logic.reserve(_quantities(items), order_id)
    except (stock_logic.InsufficientStock, stock_logic.ReservationReleased) as error:
        raise _RpcError(
            grpc.StatusCode.FAILED_PRECONDITION,
            error.message,
        )

    return inventory_pb2.StockResponse(success=True)


def release_stock(items, order_id: str = "") -> inventory_pb2.StockResponse:
    try:
        stock_logic.release(_quantities(items), order_id)
    except stock_logic.ProductNotFound as error:
        raise _RpcError(
            grpc.StatusCode.NOT_FOUND,
            error.message,
        )

    return inventory_pb2.StockResponse(success=True)


class InventoryServicer(
    inventory_pb2_grpc.InventoryServiceServicer
):
    """Translates gRPC calls and errors."""

    def _run(self, context, operation, *args):
        name = operation.__name__

        # Lab 9: with mTLS, a certificate signed by our CA is not enough,
        # the caller must also be an allowed service.
        if os.getenv("GRPC_TLS_DIR"):
            caller = [
                value.decode()
                for value in context.auth_context().get("x509_common_name", [])
            ]
            allowed = os.getenv("GRPC_ALLOWED_CLIENTS", "orders").split(",")
            if not set(caller) & set(allowed):
                logger.warning("gRPC %s refused for caller %s", name, caller)
                context.abort(
                    grpc.StatusCode.PERMISSION_DENIED,
                    "This service is not allowed to call Inventory.",
                )

        try:
            response = operation(*args)

            logger.info(
                "gRPC %s OK -> %s",
                name,
                str(response).replace("\n", " ").strip(),
            )

            return response

        except _RpcError as error:
            logger.info(
                "gRPC %s -> %s: %s",
                name,
                error.code.name,
                error.message,
            )
            context.abort(error.code, error.message)

        except psycopg.Error:
            logger.exception("Inventory PostgreSQL database error")
            context.abort(
                grpc.StatusCode.INTERNAL,
                "Internal inventory error",
            )

    def CheckAvailability(self, request, context):
        return self._run(
            context,
            check_availability,
            request.productId,
            request.quantity,
        )

    def ReserveStock(self, request, context):
        return self._run(
            context,
            reserve_stock,
            request.items,
            request.orderId,
        )

    def ReleaseStock(self, request, context):
        return self._run(
            context,
            release_stock,
            request.items,
            request.orderId,
        )


def grpc_port() -> int:
    return int(
        os.getenv(
            "INVENTORY_GRPC_PORT",
            str(DEFAULT_GRPC_PORT),
        )
    )


def create_server(port: Optional[int] = None) -> grpc.Server:
    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=10)
    )

    inventory_pb2_grpc.add_InventoryServiceServicer_to_server(
        InventoryServicer(),
        server,
    )

    address = f"[::]:{grpc_port() if port is None else port}"
    tls_dir = os.getenv("GRPC_TLS_DIR")

    if tls_dir:
        read = lambda name: (Path(tls_dir) / name).read_bytes()
        bound = server.add_secure_port(address, grpc.ssl_server_credentials(
            [(read("tls.key"), read("tls.crt"))],
            root_certificates=read("ca.crt"),
            require_client_auth=True,
        ))
    else:
        bound = server.add_insecure_port(address)

    if bound == 0:
        raise RuntimeError(
            f"Could not bind the gRPC server to port "
            f"{port or grpc_port()}"
        )

    server.bound_port = bound
    return server


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    database.initialize_database()

    srv = create_server()
    srv.start()

    logger.info(
        "Inventory gRPC server listening on port %s",
        srv.bound_port,
    )

    srv.wait_for_termination()
