"""Q7, Q10 and Q12 against a running Inventory started with the TEST keys of ./secrets.

    python lab9/verify.py
It changes the stock of product 1 and puts the old value back.
"""
import datetime as dt
import sys
from pathlib import Path

import grpc
import httpx
import jwt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import inventory_pb2  # noqa: E402
import inventory_pb2_grpc  # noqa: E402

REST = "http://localhost:8083"
GRPC = "localhost:50051"
S = Path("secrets")


def token(minutes=15, **claims):
    now = dt.datetime.now(dt.timezone.utc)
    return jwt.encode({"iss": "auth-service", "aud": "msoa-api", "sub": "test", "iat": now,
                       "exp": now + dt.timedelta(minutes=minutes), **claims},
                      (S / "jwt/private.pem").read_bytes(), algorithm="RS256")


def call(label, method, path, bearer=None, **kw):
    headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
    r = httpx.request(method, REST + path, headers=headers, timeout=10, **kw)
    print(f"{label:45} {method:4} {path:25} -> {r.status_code}")
    return r


def rpc(label, folder=None, name=None):
    ca = (S / "tls/ca.crt").read_bytes()
    key = cert = None
    if name:
        key = (S / folder / f"{name}.key").read_bytes()
        cert = (S / folder / f"{name}.crt").read_bytes()
    with grpc.secure_channel(GRPC, grpc.ssl_channel_credentials(ca, key, cert)) as channel:
        try:
            r = inventory_pb2_grpc.InventoryServiceStub(channel).CheckAvailability(
                inventory_pb2.AvailabilityRequest(productId="1", quantity=1), timeout=3)
            result = f"OK (available={r.available})"
        except grpc.RpcError as error:
            result = error.code().name
    print(f"{label:45} gRPC -> {result}")


if __name__ == "__main__":
    admin, customer = token(role="ADMIN"), token(role="CUSTOMER")
    print("--- Q7 JWT")
    call("a. no token", "GET", "/api/inventory")
    call("b. expired token", "GET", "/api/inventory", token(minutes=-5, role="ADMIN"))
    call("b. invalid token", "GET", "/api/inventory", admin[:-6] + "AAAAAA")
    call("c. CUSTOMER", "GET", "/api/inventory", customer)
    old = call("d. ADMIN", "GET", "/api/inventory", admin).json()[0]["stock"]
    print("--- Q12 stock partner")
    read = token(scope="inventory:read")
    both = token(scope="inventory:read inventory:update")
    call("read scope, consult", "GET", "/api/inventory", read)
    call("read scope, update", "PUT", "/api/inventory/1", read, json={"quantity": old + 1})
    call("update scope, update", "PUT", "/api/inventory/1", both, json={"quantity": old + 1})
    call("partner, reserve (not granted)", "POST", "/api/inventory/reserve", both,
         json={"items": [{"productId": 1, "quantity": 1}]})
    call("accountant scope, consult", "GET", "/api/inventory", token(scope="payments:read"))
    call("restore old value", "PUT", "/api/inventory/1", admin, json={"quantity": old})
    print("--- Q10 mTLS (port 50051)")
    rpc("a. trusted certificate of orders", "tls", "orders")
    rpc("b. no client certificate")
    rpc("c. certificate from an unknown CA", "rogue", "orders")
    rpc("trusted certificate of shipping", "tls", "shipping")
