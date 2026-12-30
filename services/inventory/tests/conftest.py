import os
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import database


@pytest.fixture
def postgres_test_db(monkeypatch):
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise RuntimeError("DATABASE_URL environment variable is missing")

    parsed_url = urlsplit(database_url)

    if parsed_url.scheme not in ("postgresql", "postgres"):
        raise RuntimeError("Invalid PostgreSQL DATABASE_URL")

    test_url = urlunsplit((
        parsed_url.scheme,
        parsed_url.netloc,
        "/inventory_test_db",
        parsed_url.query,
        parsed_url.fragment,
    ))

    monkeypatch.setattr(database, "DATABASE_URL", test_url)

    # Verify the database before modifying any data.
    with database.get_connection() as conn:
        row = conn.execute(
            "SELECT current_database() AS name"
        ).fetchone()

        if row["name"] != "inventory_test_db":
            raise RuntimeError("Wrong database: tests cancelled")

    database.initialize_database()

    # Reset stock only in the test database.
    with database.get_connection() as conn:
        conn.execute("TRUNCATE TABLE stock, inventory_reservations CASCADE")

        for product_id, quantity in [
            (1, 12),
            (2, 20),
            (3, 8),
            (4, 25),
            (5, 10),
            (6, 15),
        ]:
            conn.execute(
                """
                INSERT INTO stock
                    (product_id, quantity, updated_at)
                VALUES (%s, %s, CURRENT_TIMESTAMP)
                """,
                (product_id, quantity),
            )

    yield