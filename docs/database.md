# Database

Primary store: **Supabase (PostgreSQL)**.
Optional local fallback: `docker compose up -d` (Postgres + Redis).

Apply migrations in order from `apps/api/migrations/`.
`001_initial.sql` creates all core tables and seeds EUR/USD, GBP/USD,
XAU/USD plus the `mt5-bridge` data source.
Apply `003_broker_credentials.sql` before deploying broker credential storage.
Broker credentials are stored encrypted in `trading_accounts` and are never
included in account API responses.

## Tables

users, subscriptions, instruments, data_sources, market_candles,
ai_models, predictions, prediction_results, trading_accounts,
execution_settings, orders, trades, risk_events, audit_logs

`trading_accounts.platform` identifies the adapter (`mt4`, `mt5`, `ctrader`,
`ibkr`, or `oanda`). `broker_credentials_encrypted` contains Fernet-encrypted
platform credentials; configure `BROKER_CREDENTIALS_ENCRYPTION_KEY` before
accepting credentials. Keep this key stable and back it up separately from
PostgreSQL; changing it makes existing credentials undecryptable.

## Planned production additions

- Partitioning for `market_candles` / tick data
- Immutable prediction snapshots
- Provider-specific symbol mappings
- Account authorization records
- Order idempotency keys
- Transactional outbox for reliable event delivery
- Redis pub/sub for WebSocket fan-out (`/ws/markets`, `/ws/signals`,
  `/ws/trading`, `/ws/notifications`)
