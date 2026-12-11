import os
import sqlite3

DB_DIR = os.path.join(os.path.dirname(__file__), "db")
DB_PATH = os.path.join(DB_DIR, "auth.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def initialize_database():
    """Create the users table and the demo account when they are missing.

    Needed in a fresh container (Lab 6): db/*.db is not copied into the image,
    so the service must build its own database from db/schema.sql and
    db/seed.sql, like the other services do. Safe to run on every start:
    an existing database and its users are left untouched.
    """
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        has_users_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'users'"
        ).fetchone()
        if not has_users_table:
            with open(os.path.join(DB_DIR, "schema.sql"), encoding="utf-8") as f:
                conn.executescript(f.read())
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            with open(os.path.join(DB_DIR, "seed.sql"), encoding="utf-8") as f:
                conn.executescript(f.read())
        conn.commit()
    finally:
        conn.close()
