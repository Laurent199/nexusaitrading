-- NEXUS Trading Signals — initial schema (Supabase / PostgreSQL)
-- Run in the Supabase SQL editor or via `supabase db push`.
-- Note: Supabase provides gen_random_uuid() via pgcrypto; enable if needed.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name VARCHAR(150),
    role VARCHAR(20) NOT NULL DEFAULT 'user',
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    plan VARCHAR(30) NOT NULL DEFAULT 'free',
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE instruments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    symbol VARCHAR(30) UNIQUE NOT NULL,
    base_currency VARCHAR(10),
    quote_currency VARCHAR(10),
    category VARCHAR(20) NOT NULL,
    enabled BOOLEAN DEFAULT TRUE
);

CREATE TABLE data_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(100) NOT NULL,
    provider_type VARCHAR(30) NOT NULL,
    enabled BOOLEAN DEFAULT TRUE,
    configuration JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE market_candles (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    instrument_id UUID REFERENCES instruments(id),
    source_id UUID REFERENCES data_sources(id),
    timeframe VARCHAR(10) NOT NULL,
    open_time TIMESTAMPTZ NOT NULL,
    open NUMERIC(20,10) NOT NULL,
    high NUMERIC(20,10) NOT NULL,
    low NUMERIC(20,10) NOT NULL,
    close NUMERIC(20,10) NOT NULL,
    tick_volume BIGINT,
    UNIQUE (instrument_id, source_id, timeframe, open_time)
);

CREATE TABLE ai_models (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    model_name VARCHAR(100) NOT NULL,
    version VARCHAR(50) NOT NULL,
    artifact_uri TEXT,
    status VARCHAR(20) DEFAULT 'testing',
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE predictions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    instrument_id UUID REFERENCES instruments(id),
    model_id UUID REFERENCES ai_models(id),
    timeframe VARCHAR(10) NOT NULL,
    direction VARCHAR(10) NOT NULL,
    probability_up NUMERIC(7,6),
    probability_down NUMERIC(7,6),
    entry_reference NUMERIC(20,10),
    target_price NUMERIC(20,10),
    stop_loss NUMERIC(20,10),
    take_profit NUMERIC(20,10),
    generated_at TIMESTAMPTZ NOT NULL,
    target_time TIMESTAMPTZ NOT NULL,
    status VARCHAR(20) DEFAULT 'active',
    features_snapshot JSONB
);

CREATE TABLE prediction_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    prediction_id UUID UNIQUE REFERENCES predictions(id),
    actual_close NUMERIC(20,10),
    actual_direction VARCHAR(10),
    directional_correct BOOLEAN,
    evaluated_at TIMESTAMPTZ
);

CREATE TABLE trading_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    platform VARCHAR(10) NOT NULL,
    broker_name VARCHAR(100),
    account_reference VARCHAR(100),
    environment VARCHAR(20) DEFAULT 'demo',
    connection_status VARCHAR(20) DEFAULT 'disconnected',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE execution_settings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id UUID NOT NULL REFERENCES trading_accounts(id),
    enabled BOOLEAN DEFAULT FALSE,
    max_risk_percent NUMERIC(6,3) DEFAULT 0.5,
    max_daily_loss_percent NUMERIC(6,3) DEFAULT 2.0,
    max_open_positions INTEGER DEFAULT 3,
    require_confirmation BOOLEAN DEFAULT TRUE,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    account_id UUID NOT NULL REFERENCES trading_accounts(id),
    prediction_id UUID REFERENCES predictions(id),
    instrument_id UUID REFERENCES instruments(id),
    side VARCHAR(10) NOT NULL,
    volume NUMERIC(12,4) NOT NULL,
    order_type VARCHAR(20) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    broker_order_reference VARCHAR(100),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE trades (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID UNIQUE REFERENCES orders(id),
    entry_price NUMERIC(20,10),
    exit_price NUMERIC(20,10),
    stop_loss NUMERIC(20,10),
    take_profit NUMERIC(20,10),
    profit_loss NUMERIC(18,4),
    commission NUMERIC(18,4),
    opened_at TIMESTAMPTZ,
    closed_at TIMESTAMPTZ
);

CREATE TABLE risk_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id),
    account_id UUID REFERENCES trading_accounts(id),
    event_type VARCHAR(50) NOT NULL,
    reason TEXT,
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE audit_logs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id UUID REFERENCES users(id),
    action VARCHAR(100) NOT NULL,
    details JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_candles_lookup
    ON market_candles(instrument_id, timeframe, open_time DESC);
CREATE INDEX idx_predictions_lookup
    ON predictions(instrument_id, timeframe, generated_at DESC);
CREATE INDEX idx_orders_account
    ON orders(account_id, created_at DESC);

-- Seed instruments
INSERT INTO instruments (symbol, base_currency, quote_currency, category) VALUES
    ('EUR/USD', 'EUR', 'USD', 'forex'),
    ('GBP/USD', 'GBP', 'USD', 'forex'),
    ('XAU/USD', 'XAU', 'USD', 'metal');

-- Seed the MT5 data source
INSERT INTO data_sources (name, provider_type, configuration)
VALUES ('mt5-bridge', 'mt5', '{}');
