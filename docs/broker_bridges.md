# Broker Bridge Contract

Trading accounts store a normalized platform value: `mt4`, `mt5`, `ctrader`,
`ibkr`, or `oanda`. API and execution code select adapters through
`services/execution/bridge_service.py`; order code should not import an
individual broker adapter.

## Platform Readiness

- `mt5` uses the existing local MetaTrader 5 bridge and its current endpoints.
- `mt4`, `ctrader`, `ibkr`, and `oanda` use `HttpBridgeAdapter` and require a
  platform-specific bridge that implements the contract below.
- A platform without a configured bridge is rejected as unavailable; it never
  silently routes to MT5.

Configure non-MT5 bridges in the API environment using `BROKER_BRIDGES`, a JSON
object keyed by canonical platform name:

```json
{
  "mt4": {"url": "https://mt4-bridge.example", "token": "..."},
  "ctrader": {"url": "https://ctrader-bridge.example", "token": "..."},
  "ibkr": {"url": "https://ibkr-bridge.example", "token": "..."},
  "oanda": {"url": "https://oanda-bridge.example", "token": "..."}
}
```

Keep URLs and bridge tokens in Render environment settings, not in source
control. The browser sends broker credentials to the API over HTTPS; the API
encrypts them with `BROKER_CREDENTIALS_ENCRYPTION_KEY` before database storage.
On verification, the selected adapter sends decrypted credentials only to
that platform's configured bridge. The bridge should retain authenticated
sessions securely and must never log credential payloads.

## Normalized HTTP Endpoints

All endpoints are relative to the configured bridge URL. Mutating requests use
`Authorization: Bearer <bridge-token>` when a token is configured.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/accounts/{account_id}/connect` | Verify/connect with `{ "credentials": { ... } }` |
| `POST` | `/accounts/{account_id}/disconnect` | Disconnect the session |
| `GET` | `/accounts/{account_id}/account` | Normalized balance/equity/account state |
| `GET` | `/accounts/{account_id}/positions` | `{ "positions": [...] }` |
| `POST` | `/accounts/{account_id}/orders` | Market order with symbol, side, volume, optional SL/TP |
| `POST` | `/accounts/{account_id}/positions/{position_id}/close` | Close a position |
| `GET` | `/accounts/{account_id}/historical/{symbol}?timeframe=M5&limit=500` | `{ "candles": [...] }` |
| `GET` | `/symbols/{symbol}/spec` | Tick/contract and volume constraints for risk sizing |
| `GET` | `/accounts/{account_id}/positions/{position_id}/deals` | `{ "deals": [...] }` for reconciliation |

Use normalized position fields (`id` or `ticket`, `symbol`, `type`, `volume`,
`price_open`, `price_current`, `profit`) and include `position_id` in successful
order responses. Historical bars use `open_time`, `open`, `high`, `low`,
`close`, and `volume`.

## Adding a Platform

Implement `BrokerInterface`, add its adapter to the `BridgeService` platform
registry, document/configure its bridge, and test account ownership, order
placement, closing, historical data, and failure handling. Risk settings stay
per account and are loaded before execution regardless of platform. Risk-based
volume sizing requires valid broker tick size/value and volume-step metadata;
execution must fail closed if those specifications are unavailable.