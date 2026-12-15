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
# Exit sophistication: break-even and trailing-stop management. Management only
# ever TIGHTENS stops, never loosens them, so it can't fight the trader's own risk.
BE_TRIGGER_ATR = float(os.environ.get("GUARDIAN_BE_TRIGGER_ATR", "1.0"))
BE_BUFFER_ATR = float(os.environ.get("GUARDIAN_BE_BUFFER_ATR", "0.2"))
TRAIL_TRIGGER_ATR = float(os.environ.get("GUARDIAN_TRAIL_TRIGGER_ATR", "2.0"))
TRAIL_DIST_ATR = float(os.environ.get("GUARDIAN_TRAIL_DIST_ATR", "1.2"))
MANAGE_ENABLED = os.environ.get("GUARDIAN_MANAGE_ENABLED", "true").lower() == "true"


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


async def modify_bracket(adapter, account_id: str, ticket, sl: float, tp: float) -> bool:
    endpoint = adapter._sessions.get(account_id) if hasattr(adapter, "_sessions") else None
    base_url = endpoint["base_url"] if endpoint else os.environ.get("MT5_BRIDGE_URL")
    token = endpoint["token"] if endpoint else os.environ.get("MT5_BRIDGE_TOKEN")
    if not base_url:
        return False
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                f"{base_url}/modify/{ticket}",
                params={"sl": sl, "tp": tp},
                headers={"Authorization": f"Bearer {token}"} if token else {},
            )
        return resp.status_code == 200
    except Exception:  # noqa: BLE001
        return False


async def manage_position(adapter, account_id: str, pos: dict, entry: float, is_buy: bool) -> str | None:
    """Break-even and ATR trailing management for an already-protected position.

    Only ever tightens the stop: for a BUY the stop can only move up, for a
    SELL only down. The take-profit is never touched.
    """
    symbol = str(pos.get("symbol", ""))
    try:
        quote = await adapter.get_quote(account_id, symbol)
        bid, ask = float(quote["bid"]), float(quote["ask"])
    except Exception:  # noqa: BLE001
        return None
    rows = await adapter.get_historical_data(account_id, symbol, "M15", 60)
    if not rows:
        return None
    a = atr(rows)
    if not a or entry <= 0:
        return None

    price = bid if is_buy else ask
    profit_dist = (price - entry) if is_buy else (entry - price)
    cur_sl = float(pos.get("sl") or 0.0)
    cur_tp = float(pos.get("tp") or 0.0)
    if profit_dist <= 0:
        return None

    new_sl = None
    tag = None
    if profit_dist >= TRAIL_TRIGGER_ATR * a:
        candidate = price - TRAIL_DIST_ATR * a if is_buy else price + TRAIL_DIST_ATR * a
        tighter = (is_buy and candidate > cur_sl + 1e-9) or (not is_buy and candidate < cur_sl - 1e-9)
        if tighter:
            new_sl, tag = candidate, f"trailing {TRAIL_DIST_ATR}xATR"
    if new_sl is None and profit_dist >= BE_TRIGGER_ATR * a:
        candidate = entry + BE_BUFFER_ATR * a if is_buy else entry - BE_BUFFER_ATR * a
        tighter = (is_buy and candidate > cur_sl + 1e-9) or (not is_buy and candidate < cur_sl - 1e-9)
        if tighter:
            new_sl, tag = candidate, "break-even+"

    if new_sl is None:
        return None
    ok = await modify_bracket(adapter, account_id, pos["ticket"], new_sl, cur_tp)
    if not ok:
        return f"manage: modify failed for ticket {pos['ticket']}"
    try:
        alerter.send(
            f"NEXUS guardian: {tag} on {symbol} ticket {pos['ticket']} — stop moved to {new_sl:.5f}"
        )
    except Exception:  # noqa: BLE001
        pass
    return f"manage {symbol} ticket {pos['ticket']}: stop -> {new_sl:.5f} ({tag})"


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
            if MANAGE_ENABLED:
                entry0 = float(pos.get("price_open") or 0.0)
                is_buy0 = str(pos.get("type", "")).upper() in ("BUY", "0")
                line = await manage_position(adapter, account_id, pos, entry0, is_buy0)
                if line:
                    outcomes.append(line)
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
