"""The tests need a PostgreSQL server. Each run uses its own schema, dropped at the end."""

import os
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

SERVER_URL = os.getenv("TEST_DATABASE_URL", "postgresql://catalog:catalog@127.0.0.1:5438/catalog")
SCHEMA = f"test_{uuid4().hex}"
os.environ["DATABASE_URL"] = f"{SERVER_URL}?options=-csearch_path%3D{SCHEMA}"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="session", autouse=True)
def database():
    import main

    with psycopg.connect(SERVER_URL, autocommit=True, connect_timeout=5) as admin:
        admin.execute(f"CREATE SCHEMA {SCHEMA}")
        main.initialize_database()
        yield
        admin.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
