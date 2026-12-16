
import os
import sqlite3
from pathlib import Path


# =====================================
# DATABASE CONFIGURATION
# =====================================

BASE_DIR = Path(__file__).resolve().parent

# Directory containing schema.sql and seed.sql
DB_DIR = BASE_DIR / "db"

# Database path:
# - Local execution: services/inventory/db/inventory.db
# - Docker execution: /data/inventory.db
DB_PATH = Path(
    os.getenv(
        "INVENTORY_DB_PATH",
        str(DB_DIR / "inventory.db")
    )
)


# =====================================
# DATABASE CONNECTION
# =====================================

def get_connection():
    conn = sqlite3.connect(
        str(DB_PATH),
        timeout=10,
        isolation_level=None
    )

    conn.row_factory = sqlite3.Row

    return conn


# =====================================
# DATABASE INITIALIZATION
# =====================================

def initialize_database():
    # Create directories if they do not exist
    DB_DIR.mkdir(parents=True, exist_ok=True)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    conn = get_connection()

    try:
        # SQL initialization files remain inside db/
        schema_path = DB_DIR / "schema.sql"
        seed_path = DB_DIR / "seed.sql"

        # Check required SQL files
        if not schema_path.exists():
            raise FileNotFoundError(
                f"Database schema file not found: {schema_path}"
            )

        if not seed_path.exists():
            raise FileNotFoundError(
                f"Database seed file not found: {seed_path}"
            )

        # Create database tables
        conn.executescript(
            schema_path.read_text(encoding="utf-8")
        )

        # Initialize stock only for missing products
        conn.executescript(
            seed_path.read_text(encoding="utf-8")
        )

    finally:
        conn.close()
