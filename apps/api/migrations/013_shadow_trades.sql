-- Shadow trading: hypothetical trades the executor would have taken.
-- Completely separate from orders/trades so real performance stats stay clean.

CREATE TABLE IF NOT EXISTS shadow_trades (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    prediction_id UUID,
    symbol TEXT NOT NULL,
    timeframe TEXT,
    direction TEXT NOT NULL,
    volume NUMERIC(12, 4) NOT NULL,
    entry_price NUMERIC(20, 8) NOT NULL,
    stop_loss NUMERIC(20, 8),
    take_profit NUMERIC(20, 8),
    confidence NUMERIC(6, 5),
    risk_percent NUMERIC(6, 3),
    opened_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at TIMESTAMPTZ,
    exit_price NUMERIC(20, 8),
    profit_loss NUMERIC(14, 4),
    exit_reason TEXT
);

CREATE INDEX IF NOT EXISTS idx_shadow_trades_open ON shadow_trades (symbol) WHERE closed_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_shadow_trades_closed ON shadow_trades (closed_at);
