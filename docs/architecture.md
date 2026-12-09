# NEXUS Architecture

Six independently deployable systems communicating over authenticated
APIs and event messaging.

| System | Responsibility | Location |
|---|---|---|
| Web application | UI: dashboard, charts, signals, accounts, admin | `apps/web` |
| Backend API | Users, permissions, data delivery | `apps/api` |
| Market data engine | Collect, normalize, validate prices | `services/market-data` |
| AI engine | Directional predictions | `services/ai-engine` |
| Risk engine | Exposure + safety checks | `services/risk-engine` |
| Execution gateway | MT4/MT5 order management | `services/execution` |
| Performance engine | Backtesting + accuracy | `services/performance` |

## Data flow

```
MT5 terminal ──► python_bridge ──► market-data ──► Postgres/Redis
external feed ──────────────────►      │
                                       ▼
                                  ai-engine ──► predictions (DB)
                                       │
                                       ▼ (validated only)
                                  risk-engine ──► execution gateway ──► MT4/MT5 EA
```

The AI engine never talks to a broker. Every automated order passes the
risk engine and execution gateway. See `trading_safety.md`.

## Market data layers

1. Independent feed — reference prices/history (provider TBD: Twelve Data,
   Dukascopy, OANDA — evaluate licensing/latency/cost).
2. MT5 broker feed — execution-specific quotes, spread, slippage context.
3. Validation — missing candles, stale data, timestamp alignment, spread
   and divergence checks. Prices are never blindly averaged; every record
   carries its `source_id`.

## Environments

- Frontend: Vercel (`nexustradingsignals.com`)
- API: Linux VPS (`api.nexustradingsignals.com`)
- MT5/MT4 terminals: Windows VPS
- DB: Supabase Postgres · Cache/realtime: Redis
- Staging + production environments required before launch
