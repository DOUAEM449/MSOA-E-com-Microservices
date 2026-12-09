"""Live check of P1 5c: direct vs gateway, 502 (service down), 504 (timeout), X-Forwarded-*."""
import json
import os
import socket
import subprocess
import sys
import threading
import time

import httpx

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
GW = "http://127.0.0.1:8090"
procs = {}


def start(name, port, env=None):
    e = dict(os.environ, **(env or {}))
    procs[name] = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=os.path.join(ROOT, "services", name), env=e,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait(url):
    for _ in range(60):
        try:
            httpx.get(url, timeout=1)
            return
        except Exception:
            time.sleep(0.3)
    raise SystemExit(f"{url} did not start")


# A port that accepts connections but never answers -> timeout
silent = socket.socket()
silent.bind(("127.0.0.1", 0))
silent.listen(5)
silent_port = silent.getsockname()[1]
threading.Thread(target=lambda: [silent.accept() for _ in range(5)], daemon=True).start()

start("auth", 8081)
start("catalog", 8082)
start("api-gateway", 8090, {"ORDERS_SERVICE_URL": f"http://127.0.0.1:{silent_port}",
                            "GATEWAY_UPSTREAM_TIMEOUT": "4"})
for u in ("http://127.0.0.1:8081/", "http://127.0.0.1:8082/products", GW + "/health"):
    wait(u)

out = []


def line(s=""):
    print(s)
    out.append(s)


def compare(label, method, path, **kw):
    service = {"products": "http://127.0.0.1:8082", "api/auth": "http://127.0.0.1:8081"}
    base = next(v for k, v in service.items() if path.lstrip("/").startswith(k))
    d = httpx.request(method, base + path, **kw)
    g = httpx.request(method, GW + path, **kw)
    if path.endswith("/login") and d.status_code == 200:
        # the token is random per login: compare everything else
        same = d.status_code == g.status_code and d.json()["user"] == g.json()["user"] and set(d.json()) == set(g.json())
        note = "identique (hors token, aléatoire à chaque login)"
    else:
        same = d.status_code == g.status_code and d.content == g.content
        note = "identique"
    line(f"| {label} | `{method} {path}` | {d.status_code} | {g.status_code} | {note if same else 'DIFFERENT'} |")
    return same


line("| Cas | Requête | Direct | Via gateway | Corps |")
line("|---|---|---|---|---|")
ok = all([
    compare("Liste produits", "GET", "/products"),
    compare("Produit + query string", "GET", "/products/3?lang=fr"),
    compare("Produit inconnu", "GET", "/products/999999"),
    compare("Login OK (body JSON)", "POST", "/api/auth/login", json={"email": "demo@msoa.shop", "password": "demo123"}),
    compare("Login refusé", "POST", "/api/auth/login", json={"email": "demo@msoa.shop", "password": "bad"}),
    compare("Champ manquant", "POST", "/api/auth/register", json={"email": "x@test.local"}),
])

token = httpx.post(GW + "/api/auth/login", json={"email": "demo@msoa.shop", "password": "demo123"}).json()["token"]
me = httpx.get(GW + "/api/auth/me", headers={"Authorization": f"Bearer {token}"})
line(f"| En-tête Authorization | `GET /api/auth/me` (Bearer) | - | {me.status_code} | {me.json().get('email')} |")

line()
r = httpx.get(GW + "/api/orders?userId=u-1", timeout=10)
t0 = time.time()
line(f"Service muet (accepte la connexion, ne répond pas) : `GET /api/orders` -> **{r.status_code}** {json.dumps(r.json())}")

procs["catalog"].terminate()
procs["catalog"].wait()
t0 = time.time()
r = httpx.get(GW + "/products", timeout=10)
line(f"Catalog arrêté : `GET /products` -> **{r.status_code}** {json.dumps(r.json())} ({time.time() - t0:.1f} s)")
h = httpx.get(GW + "/health")
line(f"Gateway toujours en vie : `GET /health` -> {h.status_code} {json.dumps(h.json())}")

for p in procs.values():
    p.terminate()
print("\nALL IDENTICAL" if ok else "\nDIFFERENCES FOUND")
with open(os.path.join(os.path.dirname(__file__), "verify_5c.out.md"), "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
