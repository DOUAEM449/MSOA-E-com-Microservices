"""Create TEST keys and certificates in ./secrets (ignored by git).

In the team deployment, use the public key of Auth and certificates signed by the team CA.
    python lab9/make_secrets.py
"""
import datetime as dt
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID as EKU, NameOID

ROOT = Path("secrets")


def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def save_key(path, k):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(k.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))


def certificate(cn, public_key, issuer_cn, issuer_key, usage=None, names=()):
    now = dt.datetime.now(dt.timezone.utc)
    name = lambda v: x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, v)])
    ca = usage is None
    b = (x509.CertificateBuilder().subject_name(name(cn)).issuer_name(name(issuer_cn))
         .public_key(public_key).serial_number(x509.random_serial_number())
         .not_valid_before(now - dt.timedelta(minutes=5))
         .not_valid_after(now + dt.timedelta(days=90))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), False)
         .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), False)
         .add_extension(x509.KeyUsage(
             digital_signature=not ca, content_commitment=False, key_encipherment=not ca,
             data_encipherment=False, key_agreement=False, key_cert_sign=ca, crl_sign=ca,
             encipher_only=False, decipher_only=False), True))
    if usage:
        b = b.add_extension(x509.ExtendedKeyUsage([usage]), False)
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names or (cn,)]), False)
    return b.sign(issuer_key, hashes.SHA256()).public_bytes(ser.Encoding.PEM)


def authority(folder, cn):
    k = key()
    save_key(folder / "ca.key", k)
    (folder / "ca.crt").write_bytes(certificate(cn, k.public_key(), cn, k))
    return cn, k


def issue(ca, folder, cn, usage, names=()):
    k = key()
    save_key(folder / f"{cn}.key", k)
    (folder / f"{cn}.crt").write_bytes(certificate(cn, k.public_key(), ca[0], ca[1], usage, names))


if __name__ == "__main__":
    if ROOT.exists():
        raise SystemExit("./secrets already exists, nothing changed.")
    jwt_key = key()
    save_key(ROOT / "jwt/private.pem", jwt_key)
    (ROOT / "jwt/public.pem").write_bytes(jwt_key.public_key().public_bytes(
        ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo))
    tls = ROOT / "tls"
    ca = authority(tls, "MSOA internal CA")
    issue(ca, tls, "inventory", EKU.SERVER_AUTH, ("inventory", "localhost"))
    issue(ca, tls, "orders", EKU.CLIENT_AUTH)
    issue(ca, tls, "shipping", EKU.CLIENT_AUTH)            # trusted CA, not allowed
    issue(authority(ROOT / "rogue", "Rogue CA"), ROOT / "rogue", "orders", EKU.CLIENT_AUTH)
    # the files read by the Inventory server
    server = ROOT / "server"
    server.mkdir()
    for source, target in (("inventory.crt", "tls.crt"), ("inventory.key", "tls.key"), ("ca.crt", "ca.crt")):
        (server / target).write_bytes((tls / source).read_bytes())
    print("Created ./secrets")
