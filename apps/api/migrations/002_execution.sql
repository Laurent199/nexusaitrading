-- Sprint 5: execution gateway support
ALTER TABLE orders
    ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(100),
    ADD COLUMN IF NOT EXISTS error TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_idempotency
    ON orders(idempotency_key) WHERE idempotency_key IS NOT NULL;
