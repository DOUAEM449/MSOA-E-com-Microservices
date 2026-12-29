#!/usr/bin/env bash
# Lab 9: create the JWT key pair and the internal certificates in ./secrets (ignored by git).
# Existing files are kept: delete ./secrets yourself to start again.
set -euo pipefail
export MSYS_NO_PATHCONV=1          # Git Bash would rewrite "/CN=..." as a Windows path
cd "$(dirname "$0")"
# Test the key, not the folder: Docker creates an empty secrets/jwt when Auth starts before this script.
if [ -e secrets/jwt/private.pem ]; then echo "./secrets already exists, nothing changed."; exit 0; fi
umask 077
mkdir -p secrets/jwt secrets/tls secrets/test && cd secrets

# --- JWT: Auth signs with private.pem, every service verifies with public.pem
openssl genpkey -quiet -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out jwt/private.pem
openssl pkey -in jwt/private.pem -pubout -out jwt/public.pem

# --- mTLS
make_ca() {     # directory, name
  openssl req -x509 -newkey rsa:2048 -noenc -days 365 -subj "/CN=$2" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -keyout "$1/ca.key" -out "$1/ca.crt" 2>/dev/null
}
make_cert() {   # CA directory, output prefix, service name, serverAuth|clientAuth
  openssl req -newkey rsa:2048 -noenc -subj "/CN=$3" -keyout "$2.key" -out "$2.csr" 2>/dev/null
  printf 'basicConstraints=CA:FALSE\nkeyUsage=digitalSignature\nextendedKeyUsage=%s\nsubjectAltName=DNS:%s\n' "$4" "$3" > "$2.ext"
  openssl x509 -req -in "$2.csr" -CA "$1/ca.crt" -CAkey "$1/ca.key" -days 90 -extfile "$2.ext" -out "$2.crt" 2>/dev/null
  rm "$2.csr" "$2.ext"
}
make_ca tls "MSOA internal CA"
make_cert tls tls/auth        auth        serverAuth    # server certificate of Auth
make_cert tls tls/api-gateway api-gateway clientAuth    # client certificate of the Gateway

# --- Only for the tests of Q10
make_cert tls test/shipping shipping clientAuth         # trusted CA, but not the Gateway
mkdir -p test/rogue && make_ca test/rogue "Rogue CA"
make_cert test/rogue test/rogue/api-gateway api-gateway clientAuth   # right name, unknown CA
echo "Created ./secrets"
