"""The tests need the PostgreSQL container: docker compose up -d orders-db

Each test gets its own empty schema, dropped at the end: real orders are not touched.
"""

import os
import sys
from uuid import uuid4

import psycopg
import pytest

sys.path.insert(0, os.path.dirname(__file__))
import keys  # noqa: E402,F401  (sets JWT_PUBLIC_KEY_FILE)

# No Kafka in the tests: the events stay in the order_outbox table.
os.environ["KAFKA_BOOTSTRAP_SERVERS"] = ""

SERVER_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql://orders:orders@127.0.0.1:5434/orders"
)


@pytest.fixture
def database_url():
    schema = f"test_{uuid4().hex}"
    with psycopg.connect(SERVER_URL, autocommit=True, connect_timeout=5) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        yield f"{SERVER_URL}?options=-csearch_path%3D{schema}"
        admin.execute(f"DROP SCHEMA {schema} CASCADE")
