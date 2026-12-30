# Payments Service

| Property     | Value                          |
|--------------|--------------------------------|
| **Port**     | 8085                           |
| **Owner**    | Taha                           |
| **Stack**    | Python 3 · FastAPI · PostgreSQL |
| **Database** | PostgreSQL 16 (`payments-db` in `compose.yaml`) |

## Folder contents

| Path | Content |
|---|---|
| `*.py`, `requirements.txt`, `Dockerfile` | Service code and image |
| `db/` | SQLite database provided at the start (source of the Lab 8 migration) |
| `migrate_sqlite.py` | Copies the SQLite payments to PostgreSQL (Lab 8) |
| `security.py` | Who may call each endpoint: JWT, scopes, client certificate (Lab 9) |
| `mtls_server.py` | The same application over mTLS, for the calls of Orders (Lab 9) |
| `tools/` | Creates the mTLS certificates (Lab 9) |
| `k8s/` | Kubernetes files (Labs 7 and 9) and NGINX (Lab 7) |
| `tests/`, `postman/` | Automated tests and Postman collection |
| [`docs/lab6-payments-answers.md`](docs/lab6-payments-answers.md) | Lab 6 answers (Docker) |
| [`docs/lab7-payments-answers.md`](docs/lab7-payments-answers.md) | Lab 7 answers (Kubernetes) |
| [`docs/lab8-payments-answers.md`](docs/lab8-payments-answers.md) | Lab 8 answers (PostgreSQL, Saga, events) |
| [`docs/lab9-payments-answers.md`](docs/lab9-payments-answers.md) | Lab 9 answers (autoscaling, JWT, mTLS, OAuth 2.0) |
| [`docs/evidence/`](docs/evidence/) | Test outputs for Labs 6 to 9 |

## Endpoints

| Method | Path | Description | Who (Lab 9) |
|--------|------|-------------|-------------|
| GET | `/api/payments` | List all payments | `ADMIN`, or scope `payments:read` |
| GET | `/api/payments/order/{orderId}` | Get payment by order ID | who paid it, `ADMIN`, or scope `payments:read` |
| POST | `/api/payments` | Create a payment `{"orderId","method"}` | the owner of the order |
| POST | `/api/payments/order/{orderId}/refund` | Refund the payment of a cancelled order (idempotent) | Orders, on port 8445 with its certificate |
| GET | `/health` | Health check | everyone |

## How to run

PostgreSQL must be running first (also before `scripts/start-services.ps1`):

```bash
bash services/auth/make_secrets.sh   # once, in Git Bash: JWT keys and CA of the team
docker compose up -d --wait payments-db
cd services/payments
pip install -r requirements.txt
python tools/generate_certs.py       # once: mTLS certificates, in certs/ (never committed)
python main.py                       # HTTP, for the gateway
python mtls_server.py                # mTLS, for Orders (second terminal)
```

The service starts on **http://localhost:8085**, and **https://localhost:8445** for Orders. It refuses to start without the public key of Auth.

The token is the one returned by `POST /api/auth/login`.

With Compose, `payments` and `payments-mtls` start with the other services, once the keys and certificates exist:

```bash
bash services/auth/make_secrets.sh
bash scripts/make_service_certs.sh   # --force if ./secrets was created before Payments 3.0
docker compose up -d
```

Orders 3.0 only accepts Payments with its certificate, so the full scenario needs Compose or Kubernetes.

The detailed contract is available in [API_CONTRACT.md](API_CONTRACT.md).

## Run tests

The tests use the `payments-db` container, each in its own temporary schema. Without it, they are skipped.

```bash
docker compose up -d --wait payments-db
cd services/payments
python -m pytest tests/ -v
```

## Postman

Import `postman/payments.postman_collection.json` into Postman.
Set the `token` variable (see its description) and the `orderId` variable to a valid `PENDING_PAYMENT` order ID before running the "Create payment - 201 success" request.

## Environment variables

| Variable     | Default                    | Description               |
|--------------|----------------------------|---------------------------|
| `DATABASE_URL` | `postgresql://payments:payments@127.0.0.1:5436/payments` | PostgreSQL database (Lab 8) |
| `ORDERS_URL` | `http://127.0.0.1:8084`    | URL of the Orders service. With `https://`, Payments shows its certificate (Lab 9) |
| `JWT_PUBLIC_KEY_FILE` | `../auth/secrets/jwt/public.pem` | Public key of Auth (Lab 9) |
| `TLS_DIR` | `certs/server` | `tls.crt`, `tls.key` and `ca.crt`, for the mTLS server and the calls to Orders (Lab 9) |
| `MTLS_PORT` | `8445` | Port of `mtls_server.py` (Lab 9) |
| `RABBITMQ_URL` | `amqp://guest:guest@localhost:5672/%2F` | RabbitMQ broker (Lab 4) |
| `KAFKA_BOOTSTRAP_SERVERS` | `localhost:9092` | Kafka broker (Labs 4 and 8) |
| `KAFKA_TOPIC` | `ecommerce-events` | Topic of the business events |

## Business rules

- Payment reads the order total from Orders service (never from frontend)
- Only orders with status `PENDING_PAYMENT` can be paid
- Duplicate payment for the same order → 409
- The payment is saved as `PENDING`, the order is updated to `PAID`, then the payment becomes `SUCCESS`
- If Orders refuses, the `PENDING` payment is deleted and an error is returned (409 / 502 / 503)
- If the answer of Orders is lost, the payment stays `PENDING` (503) and a periodic task settles it
- A customer pays only their own orders and sees only their own payments (Lab 9)
- Only Orders can ask for a refund, and only for a `CANCELLED` order; the payment is kept as `REFUNDED`
- Each change of a payment writes its Kafka event in the same transaction (`payments_outbox`); it is sent as soon as Kafka is available
- If PostgreSQL is unavailable → 503
- If Orders service is unavailable → 503
- Errors are always JSON `{"message": "..."}`; invalid or missing fields → 400

## Shipment requests via RabbitMQ (Lab 4)

Once the order is `PAID`, Payments publishes a `ShipmentRequested` message to the durable queue `shipping_requests`. The Shipping service consumes it. Contract: `docs/LAB4_CONTRACTS.md` §2. Code: `messaging.py`.

- The response is returned without waiting for Shipping.
- One connection and channel are reused. The connection is opened on the first payment, so Payments starts even if RabbitMQ is down.
- Messages are persistent, publisher confirms are on, and a lost connection is retried once.
- If RabbitMQ is unavailable, the payment still succeeds (201). The failure is logged as a warning: `ShipmentRequested for order … was NOT published`.

Check it by hand: with Shipping stopped, pay an order, then open http://localhost:15672 → Queues → `shipping_requests`. You should see **Ready = 1**.
