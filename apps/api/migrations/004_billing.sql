-- NEXUS Trading Signals — billing & subscriptions (Sprint: monetization)
-- Safe to run on databases that already applied 001-003.

CREATE TABLE IF NOT EXISTS subscription_plans (
    slug            VARCHAR(30) PRIMARY KEY,
    name            VARCHAR(60) NOT NULL,
    price_usd       NUMERIC(10, 2) NOT NULL DEFAULT 0,
    interval        VARCHAR(10) NOT NULL DEFAULT 'month',  -- month | year | none
    live_accounts   INTEGER NOT NULL DEFAULT 0,            -- -1 = unlimited
    demo_accounts   INTEGER NOT NULL DEFAULT 1,
    max_sessions    INTEGER NOT NULL DEFAULT 1,            -- -1 = unlimited
    ai_tier         VARCHAR(20) NOT NULL DEFAULT 'basic',   -- basic | standard | advanced | custom
    live_execution  BOOLEAN NOT NULL DEFAULT FALSE,
    priority_exec   BOOLEAN NOT NULL DEFAULT FALSE,
    telegram_alerts BOOLEAN NOT NULL DEFAULT FALSE,
    api_access      BOOLEAN NOT NULL DEFAULT FALSE,
    support_level   VARCHAR(20) NOT NULL DEFAULT 'none',
    features        JSONB NOT NULL DEFAULT '[]'::jsonb,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS user_subscriptions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan_slug           VARCHAR(30) NOT NULL REFERENCES subscription_plans(slug),
    status              VARCHAR(20) NOT NULL DEFAULT 'active',  -- active | expired | cancelled
    billing_cycle       VARCHAR(10) NOT NULL DEFAULT 'month',   -- month | year | topup
    started_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at          TIMESTAMPTZ,
    usage_credits       INTEGER NOT NULL DEFAULT 0,             -- pay-per-usage executions
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id)
);

CREATE TABLE IF NOT EXISTS payments (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan_slug           VARCHAR(30) NOT NULL,
    billing_cycle       VARCHAR(10) NOT NULL DEFAULT 'month',
    amount_usd          NUMERIC(10, 2) NOT NULL,
    pay_currency        VARCHAR(10) NOT NULL DEFAULT 'usdttrc20',
    crypto_amount       NUMERIC(30, 12),
    pay_address         VARCHAR(120),
    payment_id          VARCHAR(64),          -- provider payment/invoice id
    tx_hash             VARCHAR(120),         -- on-chain transaction hash (audit)
    status              VARCHAR(20) NOT NULL DEFAULT 'pending', -- pending | finished | failed | expired
    order_id            VARCHAR(64) NOT NULL UNIQUE,            -- our id sent to provider
    metadata            JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    paid_at             TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_id);
CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status);
CREATE INDEX IF NOT EXISTS idx_user_subs_expires ON user_subscriptions(expires_at);

-- Seed plan catalog
INSERT INTO subscription_plans
    (slug, name, price_usd, interval, live_accounts, demo_accounts, max_sessions,
     ai_tier, live_execution, priority_exec, telegram_alerts, api_access,
     support_level, features, sort_order)
VALUES
    ('starter', 'Starter', 0, 'none', 1, 1, 1,
     'basic', FALSE, FALSE, FALSE, FALSE, 'community',
     '["Demo account analysis","Paper trading","Basic AI analysis","No live execution"]'::jsonb, 0),
    ('pro', 'Pro', 25, 'month', 1, 1, 5,
     'standard', TRUE, FALSE, FALSE, FALSE, 'email',
     '["1 live account","5 concurrent sessions","Standard AI signals","MT4/MT5 execution","Email support"]'::jsonb, 1),
    ('elite', 'Elite', 75, 'month', 3, 3, 15,
     'advanced', TRUE, TRUE, TRUE, FALSE, 'priority',
     '["3 live accounts","15 concurrent sessions","Advanced AI tactics","Priority execution","Telegram alerts"]'::jsonb, 2),
    ('institutional', 'Institutional', 150, 'month', -1, -1, -1,
     'custom', TRUE, TRUE, TRUE, TRUE, 'dedicated',
     '["Unlimited live accounts","Unlimited sessions","Custom AI risk profiles","API access","Dedicated support"]'::jsonb, 3)
ON CONFLICT (slug) DO NOTHING;
