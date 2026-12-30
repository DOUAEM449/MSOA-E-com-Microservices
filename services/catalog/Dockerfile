FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --retries 10 --timeout 60 -r requirements.txt

COPY . .

EXPOSE 8082

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8082", "--ssl-certfile", "/run/tls/catalog.crt", "--ssl-keyfile", "/run/tls/catalog.key", "--ssl-ca-certs", "/run/tls/ca.crt", "--ssl-cert-reqs", "2"]
