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

CERTS = Path(__file__).resolve().parent / "certs"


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
    return uvicorn.Config(
        app,
        host=host,
        port=port,
        http=ClientCertificateProtocol,
        ssl_certfile=os.getenv("TLS_CERT_FILE", str(CERTS / "payments.crt")),
        ssl_keyfile=os.getenv("TLS_KEY_FILE", str(CERTS / "payments.key")),
        ssl_ca_certs=os.getenv("TLS_CA_FILE", str(CERTS / "ca.crt")),
        ssl_cert_reqs=ssl.CERT_REQUIRED,  # this line makes TLS mutual
    )


if __name__ == "__main__":
    uvicorn.Server(server_config(port=int(os.getenv("MTLS_PORT", "8445")))).run()
