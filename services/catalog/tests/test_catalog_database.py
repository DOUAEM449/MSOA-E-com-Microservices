"""A fresh container has no catalog.db: the service must build it (Lab 6)."""

import sqlite3

import main


def test_fresh_database_is_built_once(tmp_path, monkeypatch):
    path = tmp_path / "db" / "catalog.db"
    monkeypatch.setattr(main, "DATABASE_PATH", path)

    main.initialize_database()
    first = sqlite3.connect(path).execute("SELECT COUNT(*) FROM products").fetchone()[0]
    main.initialize_database()  # restart: no duplicate, no error
    second = sqlite3.connect(path).execute("SELECT COUNT(*) FROM products").fetchone()[0]

    assert first > 0
    assert second == first
