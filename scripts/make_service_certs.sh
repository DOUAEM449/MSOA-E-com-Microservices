#!/usr/bin/env bash
# Lab 9 (mTLS): one certificate per microservice in ./secrets (ignored by git), signed by the
# CA of the team. Run once in Git Bash, from anywhere:
#   bash services/auth/make_secrets.sh       JWT keys and CA
#   bash scripts/make_service_certs.sh       this script; --force replaces the certificates
# Each container receives only its own folder: ca.crt, tls.crt, tls.key.
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."
CA=services/auth/secrets/tls
[ -e "$CA/ca.key" ] || { echo "Run first: bash services/auth/make_secrets.sh"; exit 1; }
if [ -e secrets/orders/tls.key ] && [ "${1:-}" != "--force" ]; then echo "./secrets already exists, nothing changed."; exit 0; fi
umask 077

make_cert() {   # CA folder, output folder, service name, extended key usages, second DNS name
  mkdir -p "$2"
  openssl req -newkey rsa:2048 -noenc -subj "/CN=$3" -keyout "$2/tls.key" -out "$2/csr" 2>/dev/null
  printf 'basicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=%s\nsubjectAltName=DNS:%s\n' "$4" "$3${5:+,DNS:$5}" > "$2/ext"
  openssl x509 -req -in "$2/csr" -CA "$1/ca.crt" -CAkey "$1/ca.key" -days 90 -extfile "$2/ext" -out "$2/tls.crt" 2>/dev/null
  rm "$2/csr" "$2/ext"
  cp "$CA/ca.crt" "$2/ca.crt"
}
make_cert "$CA" secrets/orders    orders    serverAuth,clientAuth   # called by Payments and Shipping, calls Inventory
make_cert "$CA" secrets/inventory inventory serverAuth
make_cert "$CA" secrets/payments  payments  serverAuth,clientAuth payments-mtls   # calls Orders, called by it for refunds
make_cert "$CA" secrets/shipping  shipping  clientAuth
make_cert services/auth/secrets/test/rogue secrets/test/rogue-payments payments clientAuth   # Q10c: right name, unknown CA
# ./secrets itself stays private (700), but the user of each container must read its folder.
chmod -R a+rX secrets/*
echo "Created ./secrets"
