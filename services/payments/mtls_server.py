"""
Lab 9 (Q9) - The Payments application for the other microservices, over mTLS.

    python mtls_server.py        # https://0.0.0.0:8445

Same application as main.py. The difference is the connection: it is encrypted,
and a client without a certificate signed by our CA is rejected during the TLS
handshake, before any HTTP request. The names of the certificate are given to the
application, which decides what this client may do (security.orders_service).
"""

import os
import ssl
from pathlib import Path

import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol

# tls.crt and tls.key of Payments, and ca.crt: only clients signed by this CA may connect.
# main.py uses the same files to call Orders.
DEFAULT_TLS_DIR = Path(__file__).resolve().parent / "certs" / "server"


class ClientCertificateProtocol(H11Protocol):
    """Puts the DNS names of the client certificate in request.state.client_names."""

    def connection_made(self, transport) -> None:
        super().connection_made(transport)
        certificate = transport.get_extra_info("peercert") or {}
        names = tuple(
            value
            for kind, value in certificate.get("subjectAltName", ())
            if kind == "DNS"
        )
        self.app_state = {**self.app_state, "client_names": names}


def server_config(app="main:app", host: str = "0.0.0.0", port: int = 8445) -> uvicorn.Config:
    tls = Path(os.getenv("TLS_DIR") or DEFAULT_TLS_DIR)
    return uvicorn.Config(
        app,
        host=host,
        port=port,
        http=ClientCertificateProtocol,
        ssl_certfile=str(tls / "tls.crt"),
        ssl_keyfile=str(tls / "tls.key"),
        ssl_ca_certs=str(tls / "ca.crt"),
        ssl_cert_reqs=ssl.CERT_REQUIRED,  # this line makes TLS mutual
    )


if __name__ == "__main__":
    uvicorn.Server(server_config(port=int(os.getenv("MTLS_PORT", "8445")))).run()
