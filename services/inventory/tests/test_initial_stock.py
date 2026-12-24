"""First start of an empty database, and the SQLite migration after it."""

import sqlite3

import pytest

import database
import migrate_sqlite_to_postgres as migration


@pytest.fixture
def old_sqlite(tmp_path, monkeypatch, postgres_test_db):
    path = tmp_path / "inventory.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE stock (product_id INTEGER, quantity INTEGER, updated_at TEXT)")
    conn.execute("INSERT INTO stock VALUES (1, 7, '2026-11-07 21:47:10')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(migration, "SQLITE_PATH", path)
    monkeypatch.setattr(migration, "DATABASE_URL", database.DATABASE_URL)
    with database.get_connection() as pg:
        pg.execute("TRUNCATE TABLE stock, inventory_reservations CASCADE")
    database.initialize_database()


def stock():
    with database.get_connection() as conn:
        rows = conn.execute("SELECT product_id, quantity FROM stock").fetchall()
    return {row["product_id"]: row["quantity"] for row in rows}


def test_empty_database_gets_the_initial_stock_once(old_sqlite):
    initial = {1: 12, 2: 20, 3: 8, 4: 25, 5: 10, 6: 15}
    assert stock() == initial
    database.initialize_database()  # restart or second replica
    assert stock() == initial


def test_migration_replaces_the_initial_stock(old_sqlite):
    migration.migrate()
    assert stock() == {1: 7}


def test_migration_refuses_a_stock_already_used(old_sqlite):
    with database.get_connection() as conn:
        conn.execute("UPDATE stock SET quantity = 3, updated_at = now() WHERE product_id = 1")
    with pytest.raises(RuntimeError, match="modified rows"):
        migration.migrate()
    assert stock()[1] == 3
