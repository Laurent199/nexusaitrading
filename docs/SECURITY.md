# Security rotation runbook

Secrets that have appeared in chat transcripts, screenshots, or shared logs
should be treated as exposed and rotated. Current exposure inventory and the
exact rotation procedure for each.

## Exposure inventory (as of 2026-12-15)

| Secret | Where it lives | Exposure | Rotation difficulty |
|---|---|---|---|
| MT5 master password | `integrations/mt5/agent/agent.json` (gitignored), chat history | high — appeared in chat | manual, at broker |
| Webhook token | production DB, chat history | high — appeared in chat | one command, but breaks TradingView alerts until updated |
| Telegram bot token | `apps/api/.env` (gitignored), Render env vars, chat history | high — appeared in chat | BotFather, then update .env + Render |
| Postgres credentials | `apps/api/.env`, Render env vars | low — never in chat | Neon console |
| MT5 bridge token | `apps/api/.env`, `agent.json` | low — local only | edit both files |

Verified clean: no secret values exist in git history or tracked files
(`git grep` across all commits). `.env` and `agent.json` are gitignored.

## 1. MT5 master password — highest priority

The master password controls real money. Anyone with it plus the account
number and server name can trade the account from any MT5 terminal.

1. In the MT5 terminal: **Tools → Options → Server → Change**
2. Enter current password, set a new master password
3. Update `mt5_password` in `integrations/mt5/agent/agent.json`
4. Restart the agent (Stop → Start in the launcher)
5. Verify: `curl http://127.0.0.1:18765/health` with the bridge token —
   account login should still show

Do this when markets are quiet; open positions are unaffected (they live at
the broker), but the bridge is blind during the restart.

## 2. Webhook token

Rotating invalidates the URL embedded in any TradingView alerts — they must
be updated or signals stop flowing.

```sql
UPDATE trading_accounts
SET webhook_token = '<64 hex chars>'
WHERE account_reference = '261161136';
```

Then update the webhook URL in every TradingView alert. Generate the hex
with `python -c "import secrets; print(secrets.token_hex(32))"`.

## 3. Telegram bot token

1. In Telegram: `@BotFather` → `/mybots` → select the bot → **API Token →
   Revoke current token**
2. Update `TELEGRAM_BOT_TOKEN` in `apps/api/.env`
3. Update the same env var in the Render dashboard
4. Local services pick it up on their next restart (the watchdog respawns
   them within a minute if you kill them)

The `chat_id` does not change — it identifies your Telegram account, not
the bot.

## 4. Postgres (Neon)

1. Neon console → project → **Roles** → reset password
2. Update `DATABASE_URL` in `apps/api/.env` and in Render env vars
3. Restart local services (kill them; watchdog respawns)

Brief downtime during the swap — pipeline services reconnect automatically.

## Standing rules

- Never paste secrets into chat, tickets, or screenshots — reference them
  by name ("the bridge token in .env") and let the operator copy locally
- `.env` and `agent.json` must never be committed; both are gitignored —
  verify with `git check-ignore <path>` after any repo restructuring
- The VPS hardening checklist in `docs/VPS_DEPLOYMENT.md` applies before
  any secrets move to a cloud machine


## Rotation log

- 2026-12-15: bridge token rotated after chat exposure (VPS bridge .env, VPS api
  .env, DB encrypted credentials, PC master .env). Verified old token rejected.
- 2026-12-15: fleet provisioning token rotated (Render env + VPS fleet_config.json).
  Verified old token 401.
- Still open: Telegram bot token (BotFather), HFM master password (at broker),
  tunnel credentials json (requires new tunnel — plan with cutover experience),
  TradingView webhook token (breaks alerts — coordinate).
