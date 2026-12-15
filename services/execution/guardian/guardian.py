"""Position guardian — the manual-trader's copilot.

Every cycle, inspect open broker positions for each registered account.
Any position missing a stop-loss or take-profit (typically manual trades
placed in the MT5 terminal) gets an ATR-based bracket attached automatically.
Alerts via Telegram when it acts.

Run from apps/api:
    .venv/Scripts/python ../../services/execution/guardian/guardian.py
"""

import asyncio
import os
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[3]
for _p in (_REPO / "services", _REPO / "apps" / "api"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

_env = _REPO / "apps" / "api" / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

import asyncpg  # noqa: E402
import httpx  # noqa: E402

from app.security.broker_credentials import decrypt_credentials  # noqa: E402
from execution.bridge_service import bridge_service  # noqa: E402
from execution import alerter  # noqa: E402

USE_GLOBAL_MT5_BRIDGE = os.environ.get("GUARDIAN_USE_GLOBAL_MT5_BRIDGE", "false").lower() == "true"
INTERVAL = int(os.environ.get("GUARDIAN_INTERVAL", "30"))
ATR_SL_MULT = float(os.environ.get("GUARDIAN_SL_MULT", "1.5"))
ATR_TP_MULT = float(os.environ.get("GUARDIAN_TP_MULT", "3.0"))


def _dsn() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")


def atr(candles: list[dict], period: int = 14) -> float | None:
    if len(candles) < period + 1:
        return None
    trs = []
    for i in range(1, len(candles)):
        h = float(candles[i]["high"])
        lo = float(candles[i]["low"])
        pc = float(candles[i - 1]["close"])
        trs.append(max(h - lo, abs(h - pc), abs(lo - pc)))
    return sum(trs[-period:]) / period


async def guarded_accounts(conn):
    rows = await conn.fetch(
        """
        SELECT ta.id, ta.platform, ta.environment, ta.account_reference,
               ta.broker_credentials_encrypted
        FROM trading_accounts ta
        JOIN execution_settings es ON es.account_id = ta.id
        WHERE ta.connection_status = 'connected'
        """
    )
    return [dict(r) for r in rows]


async def protect_account(account: dict) -> list[str]:
    outcomes = []
    adapter = bridge_service.for_platform(account["platform"])
    if account["platform"] == "mt5" and USE_GLOBAL_MT5_BRIDGE:
        credentials = {}
    else:
        credentials = decrypt_credentials(account["broker_credentials_encrypted"])
    if account["account_reference"]:
        credentials.setdefault("account_number", account["account_reference"])
    credentials.setdefault(
        "environment", "live" if account.get("environment") == "live" else "practice"
    )
    account_id = str(account["id"])
    await adapter.connect(account_id, credentials)

    positions = await adapter.get_positions(account_id)
    for pos in positions:
        has_sl = float(pos.get("sl") or 0.0) > 0
        has_tp = float(pos.get("tp") or 0.0) > 0
        if has_sl and has_tp:
            continue
        symbol = str(pos.get("symbol", ""))
        rows = await adapter.get_historical_data(account_id, symbol, "M15", 60)
        if not rows:
            outcomes.append(f"no candles for {symbol} — cannot protect ticket {pos.get('ticket')}")
            continue
        a = atr(rows)
        if not a:
            continue
        entry = float(pos.get("price_open") or 0.0)
        is_buy = str(pos.get("type", "")).upper() in ("BUY", "0")
        if is_buy:
            sl = float(pos.get("sl") or 0.0) or entry - ATR_SL_MULT * a
            tp = float(pos.get("tp") or 0.0) or entry + ATR_TP_MULT * a
        else:
            sl = float(pos.get("sl") or 0.0) or entry + ATR_SL_MULT * a
            tp = float(pos.get("tp") or 0.0) or entry - ATR_TP_MULT * a

        # call the bridge modify endpoint directly (adapter has no modify verb yet)
        endpoint = adapter._sessions.get(account_id) if hasattr(adapter, "_sessions") else None
        base_url = endpoint["base_url"] if endpoint else os.environ.get("MT5_BRIDGE_URL")
        token = endpoint["token"] if endpoint else os.environ.get("MT5_BRIDGE_TOKEN")
        if not base_url:
            outcomes.append("no bridge endpoint for modify")
            continue
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.post(
                    f"{base_url}/modify/{pos['ticket']}",
                    params={"sl": sl, "tp": tp},
                    headers={"Authorization": f"Bearer {token}"} if token else {},
                )
            if resp.status_code == 200:
                outcomes.append(f"protected {symbol} ticket {pos['ticket']}: sl={sl:.2f} tp={tp:.2f}")
                alerter.send(
                    f"NEXUS guardian: attached protection to your manual trade {symbol} "
                    f"ticket {pos['ticket']} — SL {sl:.2f} TP {tp:.2f}"
                )
            else:
                outcomes.append(f"modify failed for {pos['ticket']}: HTTP {resp.status_code}")
        except Exception as e:  # noqa: BLE001
            outcomes.append(f"modify error for {pos.get('ticket')}: {e}")
    return outcomes


async def main() -> None:
    print(f"[guardian] every {INTERVAL}s", flush=True)
    conn = None
    while True:
        try:
            if conn is None or conn.is_closed():
                conn = await asyncpg.connect(_dsn(), statement_cache_size=0)
            for account in await guarded_accounts(conn):
                try:
                    for line in await protect_account(account):
                        print(f"[guardian] {line}", flush=True)
                except Exception as e:  # noqa: BLE001
                    print(f"[guardian] account error: {e}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"[guardian] {e}", flush=True)
            if conn is not None and conn.is_closed():
                conn = None
        await asyncio.sleep(INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())
