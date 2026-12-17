# Payments Service

| Property     | Value                          |
|--------------|--------------------------------|
| **Port**     | 8085                           |
| **Owner**    | Taha                           |
| **Stack**    | Python 3 · FastAPI · SQLite    |
| **Database** | `db/payments.db`               |

## Folder contents

| Path | Content |
|---|---|
| `*.py`, `requirements.txt`, `Dockerfile` | Service code and image |
| `db/` | SQLite schema, seed and starter database |
| `k8s/` | Kubernetes and NGINX files (Lab 7) |
| `tests/`, `postman/` | Automated tests and Postman collection |
| [`docs/lab6-payments-answers.md`](docs/lab6-payments-answers.md) | Lab 6 answers (Docker) |
| [`docs/lab7-payments-answers.md`](docs/lab7-payments-answers.md) | Lab 7 answers (Kubernetes) |
| [`docs/evidence/`](docs/evidence/) | Test outputs for Labs 6 and 7 |

## Endpoints

| Method | Path                            | Description                                 |
|--------|---------------------------------|---------------------------------------------|
| GET    | `/api/payments`                 | List all payments                           |
| GET    | `/api/payments/order/{orderId}` | Get payment by order ID                     |
| POST   | `/api/payments`                 | Create a payment `{"orderId","method"}`     |
| GET    | `/health`                       | Health check                                |

## How to run

```bash
cd services/payments
pip install -r requirements.txt
python main.py
```

The service starts on **http://localhost:8085**.

The detailed contract is available in [API_CONTRACT.md](API_CONTRACT.md).

## Run tests

```bash
cd services/payments
python -m pytest tests/ -v
```

## Postman

Import `postman/payments.postman_collection.json` into Postman.
Set the `orderId` variable to a valid `PENDING_PAYMENT` order ID before running the "Create payment - 201 success" request.

## Environment variables

| Variable     | Default                    | Description               |
|--------------|----------------------------|---------------------------|
| `ORDERS_URL` | `http://localhost:8084`    | URL of the Orders service |
| `RABBITMQ_URL` | `amqp://guest:guest@localhost:5672/%2F` | RabbitMQ broker (Lab 4) |

## Business rules

- Payment reads the order total from Orders service (never from frontend)
- Only orders with status `PENDING_PAYMENT` can be paid
- Duplicate payment for the same order → 409
- After a successful payment, the order status is updated to `PAID`
- If that update fails, the payment is deleted again (compensation) and an error is returned (409 / 502 / 503)
- If Orders service is unavailable → 503
- Errors are always JSON `{"message": "..."}`; invalid or missing fields → 400

## Shipment requests via RabbitMQ (Lab 4)

Once the order is `PAID`, Payments publishes a `ShipmentRequested` message to the durable queue `shipping_requests`. The Shipping service consumes it. Contract: `docs/LAB4_CONTRACTS.md` §2. Code: `messaging.py`.

- The response is returned without waiting for Shipping.
- One connection and channel are reused. The connection is opened on the first payment, so Payments starts even if RabbitMQ is down.
- Messages are persistent, publisher confirms are on, and a lost connection is retried once.
- If RabbitMQ is unavailable, the payment still succeeds (201). The failure is logged as a warning: `ShipmentRequested for order … was NOT published`.

Check it by hand: with Shipping stopped, pay an order, then open http://localhost:15672 → Queues → `shipping_requests`. You should see **Ready = 1**.
