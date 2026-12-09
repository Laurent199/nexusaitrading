# Database

Primary store: **Supabase (PostgreSQL)**.
Optional local fallback: `docker compose up -d` (Postgres + Redis).

Apply migrations in order from `apps/api/migrations/`.
`001_initial.sql` creates all core tables and seeds EUR/USD, GBP/USD,
XAU/USD plus the `mt5-bridge` data source.

## Tables

users, subscriptions, instruments, data_sources, market_candles,
ai_models, predictions, prediction_results, trading_accounts,
execution_settings, orders, trades, risk_events, audit_logs

## Planned production additions

- Partitioning for `market_candles` / tick data
- Immutable prediction snapshots
- Provider-specific symbol mappings
- Account authorization records
- Order idempotency keys
- Transactional outbox for reliable event delivery
- Redis pub/sub for WebSocket fan-out (`/ws/markets`, `/ws/signals`,
  `/ws/trading`, `/ws/notifications`)
