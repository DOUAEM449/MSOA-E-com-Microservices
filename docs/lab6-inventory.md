# Lab 6 — Inventory Microservice Containerization

## 1. Objective

The objective of this work is to containerize the Inventory microservice developed in the previous labs, publish its Docker image to Docker Hub, and prepare it for integration into the team's Docker Compose architecture.

The existing REST API and gRPC communication mechanism are preserved.

## 2. Docker Configuration

A Dockerfile was created in `services/inventory/`.

The image uses `python:3.14-slim` as its base image.

The Docker configuration:
- Sets `/app` as the working directory.
- Installs dependencies from `requirements.txt`.
- Copies the Inventory service source code.
- Exposes REST port `8083` and gRPC port `50051`.
- Starts the FastAPI application using Uvicorn.

A `.dockerignore` file excludes unnecessary files such as virtual environments, Python cache files, local environment files and the local SQLite database.

## 3. SQLite Data Persistence

To preserve inventory data across container restarts, the database path was made configurable through the `INVENTORY_DB_PATH` environment variable.

The Docker container uses:

`INVENTORY_DB_PATH=/data/inventory.db`

A named Docker volume called `inventory-data` is mounted at `/data`.

This allows the SQLite database to persist independently of the container lifecycle.

## 4. Docker Image Publication

The Inventory image was successfully published to Docker Hub.

**Image:**

`amalguerdani/inventory-service:lab6`

**Docker Hub repository:**

https://hub.docker.com/r/amalguerdani/inventory-service

## 5. Deployment with Docker Compose

The Inventory service was added to the existing Docker Compose configuration.

To avoid downloading and starting the Kafka and RabbitMQ images on a machine with limited disk space, only Inventory was started:

```powershell
docker compose up -d --no-deps inventory
```

The service uses the previously created `inventory-data` volume.

## 6. Validation and Tests

The following checks were performed:

| Test | Result |
|---|---|
| Docker container startup | Successful |
| Container healthcheck | Healthy |
| REST root endpoint `/` | HTTP 200 OK |
| REST endpoint `/api/inventory/1` | Successful |
| Product 1 stock returned | 12 units |
| gRPC server startup | Confirmed in logs |
| TCP connectivity on port 50051 | Successful |
| SQLite persistence after container restart | Verified |

The gRPC port was checked using `Test-NetConnection`. This confirms TCP connectivity but does not constitute a complete gRPC RPC call test.

## 7. Conclusion

The Inventory microservice was successfully containerized and published to Docker Hub.

Its REST and gRPC servers run in the same container, and SQLite data persistence is provided through a Docker named volume.

The service is now prepared for integration into the complete team architecture. Full architecture validation remains a collaborative team task.