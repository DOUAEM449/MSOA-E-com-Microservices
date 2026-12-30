"""Certificate that Orders shows to the other microservices (Lab 9, mTLS)."""

import ssl
from pathlib import Path


def client_context(tls_dir: str) -> ssl.SSLContext:
    """Trust only our CA, and prove that we are Orders."""
    tls = Path(tls_dir)
    context = ssl.create_default_context(cafile=str(tls / "ca.crt"))
    context.load_cert_chain(tls / "tls.crt", tls / "tls.key")
    return context
