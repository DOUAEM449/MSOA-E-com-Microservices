"""Test tokens and certificates, created for each run. Nothing here is a real secret."""

import datetime as dt
import os
import tempfile
from pathlib import Path

import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID as Usage, NameOID

FOLDER = Path(tempfile.mkdtemp(prefix="orders-tests-"))
_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
(FOLDER / "public.pem").write_bytes(
    _key.public_key().public_bytes(ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo)
)
os.environ["JWT_PUBLIC_KEY_FILE"] = str(FOLDER / "public.pem")


def token(sub="admin", minutes=30, key=_key, **claims) -> dict:
    """The Authorization header of a user or of a partner."""
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "iss": "auth-service", "aud": "msoa-api", "sub": sub,
        "iat": now - dt.timedelta(hours=1), "exp": now + dt.timedelta(minutes=minutes), **claims,
    }
    return {"Authorization": "Bearer " + jwt.encode(payload, key, "RS256")}


ADMIN = token(role="ADMIN")


def authority(name):
    key = ec.generate_private_key(ec.SECP256R1())
    return key, _certificate(name, key, name, key, x509.BasicConstraints(True, None), [])


def _certificate(name, key, issuer, issuer_key, constraints, extensions):
    now = dt.datetime.now(dt.timezone.utc)
    dn = lambda value: x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, value)])
    builder = (
        x509.CertificateBuilder().subject_name(dn(name)).issuer_name(dn(issuer))
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=1))
        .add_extension(constraints, True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), False)
        .add_extension(x509.KeyUsage(not constraints.ca, *[False] * 4, constraints.ca, constraints.ca, False, False), True)
    )
    for extension in extensions:
        builder = builder.add_extension(extension, False)
    return builder.sign(issuer_key, hashes.SHA256())


def service_folder(ca, trusted, name) -> str:
    """ca.crt, tls.crt and tls.key, like the ones of scripts/make_service_certs.sh."""
    folder = Path(tempfile.mkdtemp(dir=FOLDER))
    key = ec.generate_private_key(ec.SECP256R1())
    issuer = ca[1].subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
    certificate = _certificate(name, key, issuer, ca[0], x509.BasicConstraints(False, None), [
        x509.ExtendedKeyUsage([Usage.SERVER_AUTH, Usage.CLIENT_AUTH]),
        x509.SubjectAlternativeName([x509.DNSName(name), x509.DNSName("localhost")]),
    ])
    (folder / "ca.crt").write_bytes(trusted[1].public_bytes(ser.Encoding.PEM))
    (folder / "tls.crt").write_bytes(certificate.public_bytes(ser.Encoding.PEM))
    (folder / "tls.key").write_bytes(key.private_bytes(
        ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
    return str(folder)
