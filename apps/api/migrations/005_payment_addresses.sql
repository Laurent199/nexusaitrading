-- Admin-managed crypto receiving addresses (manual payment rail alongside NOWPayments)

CREATE TABLE IF NOT EXISTS payment_addresses (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    currency    VARCHAR(10) NOT NULL,          -- usdt | btc | eth | usdc ...
    network     VARCHAR(20) NOT NULL,          -- trc20 | bep20 | erc20 | native ...
    address     VARCHAR(160) NOT NULL,
    label       VARCHAR(80),
    enabled     BOOLEAN NOT NULL DEFAULT TRUE,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_payment_addresses_enabled ON payment_addresses(enabled);

-- Distinguish provider-processed payments from direct/manual transfers
ALTER TABLE payments ADD COLUMN IF NOT EXISTS method VARCHAR(20) NOT NULL DEFAULT 'nowpayments';
ALTER TABLE payments ADD COLUMN IF NOT EXISTS network VARCHAR(20);
