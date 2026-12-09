# inventory service - Lab 6
# python:3.12-slim: same Python version as our local .venv (3.12),
# Debian-based so grpcio / confluent-kafka install from prebuilt wheels,
# and much smaller than python:3.12 (no compilers, no docs).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1     PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first: this layer stays cached as long as requirements.txt
# does not change, so editing the code does not reinstall everything.
COPY requirements.txt .
RUN pip install --no-cache-dir --retries 10 --timeout 60 -r requirements.txt

# Application code (see .dockerignore for what is left out).
COPY . .

EXPOSE 8083
# gRPC server used by orders (Lab 3)
EXPOSE 50051

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8083"]
