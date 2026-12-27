# LAB 6 — Inventory Microservice

---

# PART II - Containerization of Microservices

## 4. Runtime environment

### 4.a. Identify the programming language, runtime version and external dependencies required by your microservice.

**Answer:**

The Inventory microservice is developed using **Python 3.14**.

It uses FastAPI to implement REST endpoints and Uvicorn as the ASGI server. It also uses gRPC for communication with other microservices and SQLite for data persistence.

The external dependencies declared in `requirements.txt` are:

- `fastapi`
- `uvicorn[standard]`
- `pydantic`
- `pytest`
- `httpx`
- `grpcio>=1.82.1`
- `protobuf>=7.35`
- `grpcio-tools`

### 4.b. Select an appropriate Docker base image. Justify your choice in terms of compatibility and image size.

**Answer:**

The selected Docker base image is `python:3.14-slim`.

It provides the Python 3.14 runtime required by the application. The slim variant contains fewer unnecessary components than the full Python image, helping reduce the base image size while maintaining compatibility with the microservice.

### 4.c. Write the corresponding FROM instruction.

**Answer:**

```dockerfile
FROM python:3.14-slim
```

---

## 5. Application files

### 5.a. Identify the files required to run your microservice.

**Answer:**

The Inventory container requires:

- `main.py`: starts the FastAPI application and its startup lifecycle.
- `requirements.txt`: declares the Python dependencies.
- Application source files: implement the Inventory REST API, database operations and gRPC server.
- Generated gRPC/Protocol Buffers Python modules and their `.proto` definitions, where required by the application.
- `db/schema.sql`: defines the SQLite database schema.
- `db/seed.sql`: initializes the database with initial data.

These files are copied into the Docker image so the microservice can run independently.

### 5.b. Which files or directories should be excluded from the build context? Justify your answer and create a.dockerignore file.

**Answer:**

Unnecessary local files should be excluded to avoid increasing the Docker build context and copying development-specific files into the image.

The `.dockerignore` file contains:

```dockerignore
.venv/
venv/
__pycache__/
*.py[cod]
.pytest_cache/
.mypy_cache/
.coverage
htmlcov/
.git/
.env
db/inventory.db
```

The local SQLite database is excluded because the container uses a persistent Docker volume. The SQL schema and seed files remain included because they are needed to initialize the database.

### 5.c. Define the working directory inside your container.

**Answer:**

The working directory is `/app`.

```dockerfile
WORKDIR /app
```

This directory contains the application files inside the container.

---

## 6. Dependency management and caching

### 6.a. Identify the command required to install your microservice’s dependencies.

**Answer:**

The dependencies are installed using:

```dockerfile
RUN pip install --no-cache-dir -r requirements.txt
```

### 6.b. Should dependencies be installed before or after copying the entire source code? Justify your answer based on Docker’s layer caching mechanism.

**Answer:**

Dependencies should be installed before copying the entire application source code.

By copying `requirements.txt` first, Docker can reuse the dependency installation layer when application source files change but the dependencies remain the same. This reduces unnecessary package installations during subsequent builds.

### 6.c. Add the corresponding COPY and RUN instructions to your Dockerfile.

**Answer:**

```dockerfile
COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY . .
```

---

## 7. Execution

### 7.a. Identify the port on which your microservice listens and declare it using EXPOSE.

**Answer:**

The Inventory microservice uses two ports:

- Port `8083` for the REST API.
- Port `50051` for the gRPC server.

Both ports are declared in the Dockerfile:

```dockerfile
EXPOSE 8083
EXPOSE 50051
```

### 7.b. Identify the command required to launch your microservice and add the corresponding CMD instruction.

**Answer:**

The FastAPI application is launched using Uvicorn. The gRPC server is also started during the FastAPI application startup lifecycle.

```dockerfile
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8083"]
```

The `0.0.0.0` host allows the application to listen on all network interfaces inside the container.

### 7.c. Does the EXPOSE instruction alone make your microservice accessible from the host machine? Justify.

**Answer:**

No. The `EXPOSE` instruction only documents the ports used by the container. It does not publish them to the host machine.

Port mapping must be configured using Docker's `-p` option or the `ports` property in Docker Compose.

For example:

```powershell
-p 8083:8083 -p 50051:50051
```

---

## 8. Image optimization

### 8.a. Does your microservice require a compilation or build phase?

**Answer:**

No separate application compilation phase is required. The Inventory microservice is a Python application executed by the Python interpreter.

Its dependencies are installed using pip. The application can then be launched directly using Uvicorn.

### 8.b. Would a multi-stage build reduce the size of your final image? Justify your answer and adapt your Dockerfile if appropriate.

**Answer:**

A multi-stage build is not necessary for the current Inventory implementation because it does not require a separate application compilation stage or a distinct set of build artifacts to transfer into a runtime image.

The `python:3.14-slim` base image is used directly to keep the Dockerfile simple and appropriate for this Python application.

---

## 9. Build and validation

### 9.a. Write the Docker command required to build your image.

**Answer:**

```powershell
docker build -t inventory-service:lab6 ./services/inventory
```

This command builds the Docker image using the Inventory Dockerfile.

### 9.b. Write the command required to instantiate a container from this image.

**Answer:**

First, create the persistent volume:

```powershell
docker volume create inventory-data
```

Then start the container:

```powershell
docker run -d `
  --name inventory-service `
  -p 8083:8083 `
  -p 50051:50051 `
  -e INVENTORY_DB_PATH=/data/inventory.db `
  -v inventory-data:/data `
  inventory-service:lab6
```

This command starts the Inventory container, maps its REST and gRPC ports, and mounts a named volume for SQLite persistence.

### 9.c. Test your existing REST endpoints and verify that the microservice remains functional.

**Answer:**

The REST API was tested after container startup.

The following commands were executed:

```powershell
Invoke-RestMethod http://localhost:8083/
Invoke-RestMethod http://localhost:8083/api/inventory/1
```

The root endpoint returned a successful response confirming that the Inventory service was running.

The product endpoint returned:

```text
productId : 1
stock     : 12
```

The container logs also confirmed that Uvicorn and the Inventory gRPC server started successfully.

The gRPC port was checked using:

```powershell
Test-NetConnection localhost -Port 50051
```

The result was `TcpTestSucceeded: True`, confirming TCP connectivity to the mapped gRPC port.

---

# PART III - Deployment with Docker Compose

## 10. Image publication and deployment architecture

### 10.a. Tag your image with your Docker Hub username, service name and version. Authenticate and publish it using docker push. Ensure your teammates have access. Have another team member retrieve it using docker pull.

**Answer:**

The Inventory Docker image was tagged and published to Docker Hub using the following repository:

`amalguerdani/inventory-service:lab6`

The commands used were:

```powershell
docker login

docker tag inventory-service:lab6 amalguerdani/inventory-service:lab6

docker push amalguerdani/inventory-service:lab6
```

The image is publicly available at:

https://hub.docker.com/r/amalguerdani/inventory-service

Another team member can retrieve the image using:

```powershell
docker pull amalguerdani/inventory-service:lab6
```

**Note:** The image publication was completed. The pull command is provided for team members; another member's successful pull should only be reported after it has actually been tested.

---

## 11. Networking and port mapping

### 11.a. Can containers communicate using localhost? Explain how they can reach each other and adapt your service configurations accordingly.

**Answer:**

No. Containers should not use `localhost` to communicate with other containers because `localhost` refers to the container itself.

When containers belong to the same Docker Compose network, they can communicate using the Compose service name and the internal container port.

For Inventory, the internal addresses are:

- REST API: `http://inventory:8083`
- gRPC server: `inventory:50051`

When a microservice runs directly on the host machine, it can use the published ports:

- REST API: `http://localhost:8083`
- gRPC server: `localhost:50051`

This allows the Inventory service to communicate with other services while preserving its existing REST and gRPC interfaces.

### 11.b. Identify which services need to be accessible from outside the Docker network. Justify your choices and configure the corresponding port mappings.

**Answer:**

For the Inventory microservice, the REST and gRPC ports are mapped to the host:

```yaml
ports:
  - "8083:8083"
  - "50051:50051"
```

Port `8083` allows access to the REST API from the host and external API Gateway when required.

Port `50051` allows the existing Orders-to-Inventory gRPC communication when the calling service runs on the host.

If Orders and Inventory both run inside the same Compose network, Orders can communicate directly with `inventory:50051` without requiring the gRPC port to be published to the host.

---

## 12. Persistence

### 12.a. Identify which data must survive container removal.

**Answer:**

The SQLite database used by the Inventory microservice must survive container removal and recreation.

It contains the stock quantities associated with products. Losing this data would result in losing inventory updates and reservations.

### 12.b. Configure the necessary persistent volumes, if applicable.

**Answer:**

A named Docker volume called `inventory-data` is used to persist the SQLite database.

The configuration is:

```yaml
environment:
  INVENTORY_DB_PATH: /data/inventory.db

volumes:
  - inventory-data:/data
```

The named volume is declared as:

```yaml
volumes:
  inventory-data:
```

Persistence was tested by reserving one unit of product `1`, restarting the container and checking that the stock remained `11`. Releasing the reserved unit restored the stock to `12`.

This confirms that the database data survives a container restart.

---

# Inventory Dockerfile

The final Dockerfile used for the Inventory microservice is:

```dockerfile
FROM python:3.14-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8083
EXPOSE 50051

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8083"]
```

---

# Conclusion

The Inventory microservice was successfully containerized using Docker.

Its Docker image was built and published to Docker Hub as `amalguerdani/inventory-service:lab6`.

The container exposes the existing REST API on port `8083` and the gRPC server on port `50051`. A named Docker volume was configured to preserve SQLite data.

REST endpoint tests, container startup logs and database persistence tests confirmed that the Inventory microservice remains operational after containerization.

The published image is ready for integration into the team's Docker Compose deployment.
