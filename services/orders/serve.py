"""Starts Orders: HTTP on 8084, and mTLS on 8444 for the other microservices (Lab 9).

Same application on both ports. On 8444 the connection is encrypted, and a client without
a certificate signed by our CA is refused during the TLS handshake. The names of the
certificate are given to the application, which decides what this client may do.

The mTLS port is opened only when TLS_DIR is set (tls.crt, tls.key, ca.crt).
"""

import asyncio
import os
import ssl
from pathlib import Path

import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol

import main

MTLS_PORT = 8444


class ClientCertificateProtocol(H11Protocol):
    """Puts the DNS names of the client certificate in request.state.client_names."""

    def connection_made(self, transport) -> None:
        super().connection_made(transport)
        certificate = transport.get_extra_info("peercert") or {}
        names = tuple(
            value for kind, value in certificate.get("subjectAltName", ()) if kind == "DNS"
        )
        self.app_state = {**self.app_state, "client_names": names}


def mtls_config(app, tls_dir: str, host: str = "0.0.0.0", port: int = MTLS_PORT) -> uvicorn.Config:
    tls = Path(tls_dir)
    return uvicorn.Config(
        app,
        host=host,
        port=port,
        http=ClientCertificateProtocol,
        lifespan="off",  # the HTTP server already runs it: one pool, one outbox relay
        ssl_certfile=str(tls / "tls.crt"),
        ssl_keyfile=str(tls / "tls.key"),
        ssl_ca_certs=str(tls / "ca.crt"),
        ssl_cert_reqs=ssl.CERT_REQUIRED,  # this line makes TLS mutual
    )


async def serve(app, port: int, tls_dir: str = "") -> None:
    http = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=port))
    running = asyncio.create_task(http.serve())
    while not http.started and not running.done():
        await asyncio.sleep(0.05)
    if tls_dir and not running.done():
        mtls = uvicorn.Server(mtls_config(app, tls_dir))
        await mtls.serve()
        http.should_exit = True
    await running


if __name__ == "__main__":
    asyncio.run(serve(main.app, main._configured_port(), os.getenv("TLS_DIR", "")))
