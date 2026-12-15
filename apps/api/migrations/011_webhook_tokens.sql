ALTER TABLE trading_accounts ADD COLUMN IF NOT EXISTS webhook_token TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS ix_trading_accounts_webhook_token ON trading_accounts (webhook_token) WHERE webhook_token IS NOT NULL;
