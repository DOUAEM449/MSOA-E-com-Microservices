# orders service - Lab 6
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

EXPOSE 8084
# mTLS, only for the other microservices (Lab 9)
EXPOSE 8444

CMD ["python", "serve.py"]
