#!/usr/bin/env bash
# Lab 9: gives the keys, certificates and passwords to Kubernetes. Nothing secret is in git.
#   bash services/auth/make_secrets.sh && bash scripts/make_service_certs.sh
#   bash scripts/k8s_secrets.sh [namespace]
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."
NS=${1:-default}
apply() { kubectl -n "$NS" create "$@" --dry-run=client -o yaml | kubectl -n "$NS" apply -f -; }

apply configmap jwt-public-key --from-file=public.pem=services/auth/secrets/jwt/public.pem
apply configmap orders-mtls-proxy --from-file=default.conf.template=deploy/orders-mtls-proxy.conf.template
for service in orders inventory payments shipping; do
  apply secret generic "$service-tls" --from-file="secrets/$service"
done
# Random values, kept when they already exist: the databases were created with them.
for service in orders payments analytics; do
  kubectl -n "$NS" get secret "$service-db" >/dev/null 2>&1 && continue
  password=$(openssl rand -hex 16)
  apply secret generic "$service-db" --from-literal=password="$password" \
    --from-literal=url="postgresql://$service:$password@$service-db:5432/$service"
done
kubectl -n "$NS" get secret api-gateway >/dev/null 2>&1 ||
  apply secret generic api-gateway --from-literal=registry-token="$(openssl rand -hex 16)"
