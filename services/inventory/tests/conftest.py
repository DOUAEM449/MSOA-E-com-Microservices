import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import database


@pytest.fixture
def postgres_test_db(monkeypatch):
    test_url = (
        "postgresql://inventory_user:inventory_pass"
        "@localhost:5433/inventory_test_db"
    )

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
        conn.execute("TRUNCATE TABLE stock")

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