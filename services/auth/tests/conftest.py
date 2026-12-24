"""The tests run on a real PostgreSQL, in a separate database (auth_test).

Start it with `docker compose up -d --wait auth-db`.
AUTH_TEST_DATABASE_URL selects another server; its database name must end with _test.
"""
import os
import sys
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TEST_URL = os.getenv("AUTH_TEST_DATABASE_URL", "postgresql://auth:auth@127.0.0.1:5437/auth_test")
TEST_DB = conninfo_to_dict(TEST_URL)["dbname"]
if not TEST_DB.endswith("_test"):
    raise RuntimeError("The tests delete data: the database name must end with _test")
os.environ["AUTH_DATABASE_URL"] = TEST_URL

from main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def test_database():
    with psycopg.connect(make_conninfo(TEST_URL, dbname="postgres"), autocommit=True, connect_timeout=5) as admin:
        name = sql.Identifier(TEST_DB)
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(name))
        yield
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))


@pytest.fixture
def db():
    """Direct connection, on an empty database."""
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS sessions, users")
        yield conn


@pytest.fixture
def client(db):
    with TestClient(app) as c:  # `with` runs the startup: tables + demo account
        yield c
