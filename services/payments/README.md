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
| `k8s/` | Kubernetes and NGINX files (Lab 7) |
| `tests/`, `postman/` | Automated tests and Postman collection |
| [`docs/lab6-payments-answers.md`](docs/lab6-payments-answers.md) | Lab 6 answers (Docker) |
| [`docs/lab7-payments-answers.md`](docs/lab7-payments-answers.md) | Lab 7 answers (Kubernetes) |
| [`docs/lab8-payments-answers.md`](docs/lab8-payments-answers.md) | Lab 8 answers (PostgreSQL, Saga, events) |
| [`docs/evidence/`](docs/evidence/) | Test outputs for Labs 6, 7 and 8 |

## Endpoints

| Method | Path                            | Description                                 |
|--------|---------------------------------|---------------------------------------------|
| GET    | `/api/payments`                 | List all payments                           |
| GET    | `/api/payments/order/{orderId}` | Get payment by order ID                     |
| POST   | `/api/payments`                 | Create a payment `{"orderId","method"}`     |
| POST   | `/api/payments/order/{orderId}/refund` | Refund the payment of a cancelled order (idempotent) |
| GET    | `/health`                       | Health check                                |

## How to run

PostgreSQL must be running first (also before `scripts/start-services.ps1`):

```bash
docker compose up -d --wait payments-db
cd services/payments
pip install -r requirements.txt
python main.py
```

The service starts on **http://localhost:8085**.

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
Set the `orderId` variable to a valid `PENDING_PAYMENT` order ID before running the "Create payment - 201 success" request.

## Environment variables

| Variable     | Default                    | Description               |
|--------------|----------------------------|---------------------------|
| `DATABASE_URL` | `postgresql://payments:payments@127.0.0.1:5436/payments` | PostgreSQL database (Lab 8) |
| `ORDERS_URL` | `http://localhost:8084`    | URL of the Orders service |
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
- Only the payment of a `CANCELLED` order can be refunded; it is kept as `REFUNDED`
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
