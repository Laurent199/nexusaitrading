-- Store encrypted, platform-specific credentials without returning them from APIs.
ALTER TABLE trading_accounts
    ADD COLUMN IF NOT EXISTS broker_credentials_encrypted TEXT;

ALTER TABLE trading_accounts
    ALTER COLUMN platform TYPE VARCHAR(24);