"""
Tests run on a real PostgreSQL, because the rules they check (UNIQUE, one refund
at a time) are enforced by the database:

    docker compose up -d payments-db
    python -m pytest tests/ -v

Each test gets its own schema, dropped at the end: the payments of the `public`
schema are never touched. Without PostgreSQL, these tests are skipped.
"""

import os
import sys
import uuid
from pathlib import Path

import psycopg
import pytest

SERVICE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SERVICE), str(SERVICE / "tools"), str(SERVICE / "tests")]

from database import DEFAULT_DATABASE_URL

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", DEFAULT_DATABASE_URL)


@pytest.fixture(scope="session")
def _postgres():
    try:
        psycopg.connect(TEST_DATABASE_URL, connect_timeout=3).close()
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL is not running: docker compose up -d payments-db")


@pytest.fixture
def db_url(_postgres):
    schema = f"test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
    yield f"{TEST_DATABASE_URL}?options=-csearch_path%3D{schema}"
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA {schema} CASCADE")
