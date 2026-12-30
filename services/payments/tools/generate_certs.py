"""
Lab 9 - Create the mTLS certificates of Payments and its clients in certs/ (never committed).

    bash ../auth/make_secrets.sh             # first: the CA of the team and the JWT keys
    python tools/generate_certs.py           # keeps an existing certs/ folder
    python tools/generate_certs.py --force   # replaces everything

    server/tls.crt, tls.key     certificate of Payments: server, and client of Orders
    server/ca.crt, ca.crt       the certificate authority every service trusts
    orders.crt/.key             client certificate of Orders, allowed to refund
    shipping.crt/.key           client certificate of Shipping: trusted, not allowed to refund
    untrusted-orders.crt/.key   says "orders", but signed by another CA (Q10c)
"""

import ipaddress
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CERTS = Path(__file__).resolve().parents[1] / "certs"
TEAM_CA = Path(__file__).resolve().parents[2] / "auth" / "secrets" / "tls"
CA_DAYS = 365
SERVICE_DAYS = 90

SERVER = ExtendedKeyUsageOID.SERVER_AUTH
CLIENT = ExtendedKeyUsageOID.CLIENT_AUTH


def _write_key(path: Path, key) -> None:
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    path.chmod(0o600)


def _write_cert(path: Path, certificate: x509.Certificate) -> None:
    path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))


def _name(common_name: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _builder(subject: x509.Name, issuer: x509.Name, public_key, issuer_key, days: int):
    now = datetime.now(timezone.utc)
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(public_key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=days))
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key), False
        )
    )


def _key_usage(ca: bool) -> x509.KeyUsage:
    return x509.KeyUsage(
        digital_signature=not ca,
        key_cert_sign=ca,
        crl_sign=ca,
        content_commitment=False,
        key_encipherment=False,
        data_encipherment=False,
        key_agreement=False,
        encipher_only=False,
        decipher_only=False,
    )


def load_ca(folder: Path):
    """The CA created by services/auth/make_secrets.sh, shared by every service."""
    key = serialization.load_pem_private_key((folder / "ca.key").read_bytes(), None)
    return key, x509.load_pem_x509_certificate((folder / "ca.crt").read_bytes())


def create_ca(common_name: str):
    key = ec.generate_private_key(ec.SECP256R1())
    name = _name(common_name)
    certificate = (
        _builder(name, name, key.public_key(), key.public_key(), CA_DAYS)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
        .add_extension(_key_usage(ca=True), True)
        .sign(key, hashes.SHA256())
    )
    return key, certificate


def create_certificate(ca, service: str, usages: list, extra_names: tuple = ()):
    """The identity of the service is the DNS name in subjectAltName, not the CN."""
    ca_key, ca_certificate = ca
    key = ec.generate_private_key(ec.SECP256R1())
    names = [x509.DNSName(service), *extra_names]
    certificate = (
        _builder(
            _name(service), ca_certificate.subject, key.public_key(),
            ca_key.public_key(), SERVICE_DAYS,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(_key_usage(ca=False), True)
        .add_extension(x509.ExtendedKeyUsage(usages), False)
        .add_extension(x509.SubjectAlternativeName(names), False)
        .sign(ca_key, hashes.SHA256())
    )
    return key, certificate


def generate(folder: Path, ca) -> None:
    (folder / "server").mkdir(parents=True, exist_ok=True)  # all that Payments receives
    for path in (folder, folder / "server"):
        _write_cert(path / "ca.crt", ca[1])  # its key stays with Auth's secrets

    pairs = {
        "server/tls": create_certificate(
            ca,
            "payments",
            [SERVER, CLIENT],
            (
                x509.DNSName("payments-mtls"),  # name in Compose and Kubernetes
                x509.DNSName("localhost"),  # tests on this machine
                x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
            ),
        ),
        "orders": create_certificate(ca, "orders", [CLIENT]),
        "shipping": create_certificate(ca, "shipping", [CLIENT]),
        "untrusted-orders": create_certificate(
            create_ca("Unknown CA"), "orders", [CLIENT]
        ),
    }
    for name, (key, certificate) in pairs.items():
        _write_key(folder / f"{name}.key", key)
        _write_cert(folder / f"{name}.crt", certificate)


if __name__ == "__main__":
    if (CERTS / "ca.crt").exists() and "--force" not in sys.argv:
        raise SystemExit(f"{CERTS} already exists. Use --force to replace it.")
    if not (TEAM_CA / "ca.key").exists():
        raise SystemExit("Run first, in Git Bash: bash services/auth/make_secrets.sh")
    generate(CERTS, load_ca(TEAM_CA))
    print(f"Created {CERTS}")
