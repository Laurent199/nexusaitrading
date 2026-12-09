# NEXUS Trading Signals — Trading safety rules

Non-negotiable constraints enforced in code:

1. Automated trading is disabled by default (`execution_settings.enabled = FALSE`,
   `TRADING_ENABLED=false` platform-wide).
2. The AI engine never sends orders to a broker. Orders flow:
   AI engine → API risk check → execution gateway → MT4/MT5 EA.
3. Users must explicitly connect and authorize their own accounts.
4. Demo accounts are supported and must be validated before live execution.
5. Server-side limits: max risk %, max daily loss %, max open positions.
6. Idempotency: duplicate signals must not create duplicate orders
   (idempotency keys land with the orders migration in Sprint 5).
7. Stale market data blocks new trades (validator in market-data engine).
8. `POST /api/v1/trading/kill-switch` disables automation for all of a
   user's accounts immediately.
9. Broker execution results are reconciled against actual positions.
10. The platform never stores broker master passwords; terminals use
    per-terminal bridge tokens.
