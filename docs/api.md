# NEXUS Trading Signals — API conventions

Base URL: `/api/v1` (local: `http://localhost:8000/api/v1`)

## Authentication

`POST /auth/register` and `POST /auth/login` return a JWT bearer token.
Send it as `Authorization: Bearer <token>` on protected endpoints.

## Endpoint groups

| Group | Prefix | Auth |
|---|---|---|
| auth | `/auth` | public (login/register) |
| users | `/users` | user |
| markets | `/markets` | public read |
| signals | `/signals` | public read |
| analysis | `/analysis` | public read |
| accounts | `/accounts` | user |
| trading | `/trading` | user |
| admin | `/admin` | admin role |
| integrations | `/integrations/mt5|mt4` | machine (signature + timestamp + replay protection) — Sprint 5 |

## Trading modes

- `manual` — signals only; user trades in their own terminal.
- `confirmation` — orders require explicit user approval.
- `automatic` — risk-engine validated orders dispatched via execution gateway.

`TRADING_ENABLED=false` in env disables all automated execution
platform-wide. Automation is off by default per account.
