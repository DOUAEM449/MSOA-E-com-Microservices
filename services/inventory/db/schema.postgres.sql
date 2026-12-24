
CREATE TABLE IF NOT EXISTS stock (
    product_id INTEGER PRIMARY KEY,
    quantity INTEGER NOT NULL CHECK (quantity >= 0),
    updated_at TIMESTAMPTZ NOT NULL
);

-- Saga: one reservation per order, so reserve and release are idempotent
CREATE TABLE IF NOT EXISTS inventory_reservations (
    order_id VARCHAR(100) PRIMARY KEY,
    status VARCHAR(20) NOT NULL CHECK (status IN ('RESERVED', 'RELEASED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS inventory_reservation_items (
    order_id VARCHAR(100) NOT NULL REFERENCES inventory_reservations(order_id),
    product_id INTEGER NOT NULL REFERENCES stock(product_id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (order_id, product_id)
);

-- CQRS: every change of stock is recorded in the same transaction (outbox)
CREATE TABLE IF NOT EXISTS stock_outbox (
    id BIGSERIAL PRIMARY KEY,
    operation VARCHAR(10) NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE OR REPLACE FUNCTION record_stock_change() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        INSERT INTO stock_outbox (operation, product_id) VALUES (TG_OP, OLD.product_id);
    ELSE
        INSERT INTO stock_outbox (operation, product_id, quantity)
        VALUES (TG_OP, NEW.product_id, NEW.quantity);
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE TRIGGER stock_changes
    AFTER INSERT OR UPDATE OR DELETE ON stock
    FOR EACH ROW EXECUTE FUNCTION record_stock_change();
