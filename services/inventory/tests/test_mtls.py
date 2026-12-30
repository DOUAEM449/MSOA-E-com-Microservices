import subprocess
import sys
from pathlib import Path

import grpc
import pytest

import grpc_server
import inventory_pb2
import inventory_pb2_grpc

SCRIPT = Path(__file__).resolve().parents[1] / "lab9" / "make_secrets.py"


@pytest.mark.parametrize("folder, name, expected", [
    ("tls", "orders", "OK"),
    ("tls", "shipping", "PERMISSION_DENIED"),
    ("rogue", "orders", "UNAVAILABLE"),
    ("tls", None, "UNAVAILABLE"),
])
def test_only_orders_gets_in(postgres_test_db, monkeypatch, tmp_path, folder, name, expected):
    subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, check=True)
    secrets = tmp_path / "secrets"
    monkeypatch.setenv("GRPC_TLS_DIR", str(secrets / "server"))
    server = grpc_server.create_server(port=0)
    server.start()
    key = (secrets / folder / f"{name}.key").read_bytes() if name else None
    cert = (secrets / folder / f"{name}.crt").read_bytes() if name else None
    credentials = grpc.ssl_channel_credentials((secrets / "tls/ca.crt").read_bytes(), key, cert)
    try:
        with grpc.secure_channel(f"localhost:{server.bound_port}", credentials) as channel:
            stub = inventory_pb2_grpc.InventoryServiceStub(channel)
            request = inventory_pb2.AvailabilityRequest(productId="1", quantity=1)
            try:
                stub.CheckAvailability(request, timeout=3)
                result = "OK"
            except grpc.RpcError as error:
                result = error.code().name
        assert result == expected
    finally:
        server.stop(grace=None).wait()
