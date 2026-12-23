
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


# =====================================
# DATABASE CONFIGURATION
# =====================================

BASE_DIR = Path(__file__).resolve().parent
DB_DIR = BASE_DIR / "db"

DATABASE_URL = os.getenv("DATABASE_URL")

SCHEMA_PATH = DB_DIR / "schema.postgres.sql"


# =====================================
# DATABASE CONNECTION
# =====================================

def get_connection():
    if not DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL environment variable is not configured"
        )

    return psycopg.connect(
        DATABASE_URL,
        row_factory=dict_row
    )


# =====================================
# DATABASE INITIALIZATION
# =====================================

def initialize_database():
    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(
            f"PostgreSQL schema file not found: {SCHEMA_PATH}"
        )

    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(8083)")
            cursor.execute(schema_sql)

            cursor.execute("SELECT COUNT(*) AS total FROM stock")
            result = cursor.fetchone()

            if result["total"] == 0:
                print(
                    "Warning: PostgreSQL stock table is empty. "
                    "No seed data was inserted."
                )

    print("PostgreSQL database initialized successfully.")
