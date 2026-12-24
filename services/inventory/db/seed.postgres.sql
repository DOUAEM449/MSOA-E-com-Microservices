-- Initial stock, inserted only when the table is empty (same values as seed.sql).
-- migrate_sqlite_to_postgres.py recognises untouched initial stock by this date.
INSERT INTO stock (product_id, quantity, updated_at)
VALUES (1, 12, '2026-11-04T10:00:00Z'),
    (2, 20, '2026-11-04T10:00:00Z'),
    (3, 8, '2026-11-04T10:00:00Z'),
    (4, 25, '2026-11-04T10:00:00Z'),
    (5, 10, '2026-11-04T10:00:00Z'),
    (6, 15, '2026-11-04T10:00:00Z');
