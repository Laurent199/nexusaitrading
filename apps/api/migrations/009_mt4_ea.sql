-- MT4 Expert Advisor pull-model: NEXUS queues commands, the on-terminal
-- EA polls and executes them, then reports results back.

-- Orders need SL/TP persisted so the EA command and result handler can use them
ALTER TABLE orders ADD COLUMN IF NOT EXISTS stop_loss NUMERIC(20, 10);
ALTER TABLE orders ADD COLUMN IF NOT EXISTS take_profit NUMERIC(20, 10);

-- EA liveness + last reported account snapshot
ALTER TABLE trading_accounts ADD COLUMN IF NOT EXISTS last_ea_seen_at TIMESTAMPTZ;
ALTER TABLE trading_accounts ADD COLUMN IF NOT EXISTS ea_info JSONB;
CREATE INDEX IF NOT EXISTS idx_trading_accounts_ea_seen ON trading_accounts(last_ea_seen_at);

-- Command queue consumed by the MT4 expert advisor
CREATE TABLE IF NOT EXISTS ea_commands (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id   UUID NOT NULL REFERENCES trading_accounts(id) ON DELETE CASCADE,
    kind         VARCHAR(10) NOT NULL,             -- open | close
    payload      JSONB NOT NULL DEFAULT '{}',
    status       VARCHAR(10) NOT NULL DEFAULT 'pending',  -- pending | sent | done | failed
    result       JSONB,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_ea_commands_account_status
    ON ea_commands(account_id, status, created_at);
