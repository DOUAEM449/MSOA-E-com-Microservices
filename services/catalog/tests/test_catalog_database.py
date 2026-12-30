"""An empty database gets the products once (Lab 6, PostgreSQL since Lab 8)."""

import main


def test_fresh_database_is_built_once():
    first = len(main.get_products())
    main.initialize_database()  # restart or second replica: no duplicate, no error
    assert first == len(main.get_products()) == 6


def test_new_product_does_not_reuse_an_id():
    with main.get_connection() as connection:
        row = connection.execute(
            "INSERT INTO products (name, category, price) VALUES ('x', 'y', 1) RETURNING id"
        ).fetchone()
        connection.rollback()
    assert row["id"] > 6
