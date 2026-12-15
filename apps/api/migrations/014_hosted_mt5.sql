-- Hosted MT5 execution: accounts can request provisioning on NEXUS-managed VPS fleet.
-- Credentials remain encrypted in broker_credentials_encrypted; these columns carry
-- only provisioning state so the fleet controller can reconcile work.

ALTER TABLE trading_accounts
    ADD COLUMN IF NOT EXISTS hosting_mode VARCHAR(20) NOT NULL DEFAULT 'self-hosted',
    ADD COLUMN IF NOT EXISTS provisioning_status VARCHAR(20) NOT NULL DEFAULT 'not_requested',
    ADD COLUMN IF NOT EXISTS provisioning_error TEXT,
    ADD COLUMN IF NOT EXISTS provisioned_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_trading_accounts_hosted_mt5
    ON trading_accounts (hosting_mode, provisioning_status)
    WHERE hosting_mode = 'hosted';
