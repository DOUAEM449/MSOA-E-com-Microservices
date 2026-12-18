import sqlite3
from pathlib import Path
import psycopg

BASE_DIR = Path(__file__).resolve().parent
SQLITE_DB = BASE_DIR / "db" / "catalog.db"

POSTGRES_DSN = (
    "host=localhost "
    "port=5433 "
    "dbname=catalog_db "
    "user=catalog_user "
    "password=CatalogLab8_2026"
)

def migrate():
    sqlite_conn = sqlite3.connect(SQLITE_DB)
    sqlite_conn.row_factory = sqlite3.Row

    try:
        rows = sqlite_conn.execute(
            """
            SELECT id, name, category, price, image, description, currency
            FROM products
            ORDER BY id
            """
        ).fetchall()

        with psycopg.connect(POSTGRES_DSN) as pg_conn:
            with pg_conn.cursor() as cursor:
                cursor.executemany(
                    """
                    INSERT INTO products
                    (id, name, category, price, image, description, currency)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        name = EXCLUDED.name,
                        category = EXCLUDED.category,
                        price = EXCLUDED.price,
                        image = EXCLUDED.image,
                        description = EXCLUDED.description,
                        currency = EXCLUDED.currency
                    """,
                    [
                        (
                            row["id"],
                            row["name"],
                            row["category"],
                            row["price"],
                            row["image"],
                            row["description"],
                            row["currency"],
                        )
                        for row in rows
                    ],
                )

            pg_conn.commit()

        print(f"Migration successful: {len(rows)} products transferred.")

    finally:
        sqlite_conn.close()


if __name__ == "__main__":
    migrate()
