"""Reconciliation — match broker deal history against DB orders/trades.

Every cycle:
  1. Load orders with a broker reference whose trade lacks profit_loss.
  2. For each, fetch the position's deals from the bridge.
  3. On an OUT deal: fill trades.exit_price/profit_loss/commission/closed_at
     and mark the order 'closed'. Positions still open are skipped.

Run from apps/api so .env resolves:
    cd apps/api && set -a && . ./.env && set +a
    .venv/Scripts/python ../../services/execution/reconciliation/reconcile.py
"""

import asyncio
import argparse
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import asyncpg

_REPO = Path(__file__).resolve().parents[3]
for p in (_REPO / "services", _REPO / "apps" / "api"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

_env = _REPO / "apps" / "api" / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

from app.security.broker_credentials import decrypt_credentials  # noqa: E402
from execution.bridge_service import bridge_service  # noqa: E402
from execution import alerter  # noqa: E402

INTERVAL = int(os.environ.get("RECONCILE_INTERVAL", "60"))
USE_GLOBAL_MT5_BRIDGE = os.environ.get("RECONCILE_USE_GLOBAL_MT5_BRIDGE", "false").lower() == "true"
ACCOUNT_ALLOWLIST = tuple(
    uuid.UUID(value.strip())
    for value in os.environ.get("RECONCILE_ACCOUNT_IDS", "").split(",")
    if value.strip()
)


def _dsn() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")


async def pending_trades(conn: asyncpg.Connection) -> list[dict]:
    query = """
        SELECT o.id AS order_id, o.broker_order_reference, o.account_id,
               o.created_at, o.stop_loss, o.take_profit,
               ta.platform, ta.environment, ta.broker_credentials_encrypted,
               t.id AS trade_id, t.entry_price, t.opened_at
        FROM orders o
        JOIN trading_accounts ta ON ta.id = o.account_id
        LEFT JOIN trades t ON t.order_id = o.id
        WHERE o.broker_order_reference IS NOT NULL
          AND o.status IN ('filled', 'closed')
          AND (t.id IS NULL OR t.profit_loss IS NULL)
    """
    if ACCOUNT_ALLOWLIST:
        query += " AND o.account_id = ANY($1::uuid[])"
        rows = await conn.fetch(query, list(ACCOUNT_ALLOWLIST))
    else:
        rows = await conn.fetch(query)
    return [dict(r) for r in rows]


def closed_trade_metrics(deals: list[dict]) -> dict | None:
    """Aggregate a completed position's broker entry/exit deal history."""
    exit_deals = [d for d in deals if d.get("entry") in ("OUT", "OUT_BY", "INOUT")]
    if not exit_deals:
        return None
    exit_deals.sort(key=lambda deal: deal.get("time", 0))
    entry_deals = [d for d in deals if d.get("entry") in ("IN", "INOUT")]
    entry_deals.sort(key=lambda deal: deal.get("time", 0))
    profit = sum(float(d.get("profit") or 0.0) for d in exit_deals)
    commission = sum(
        float(d.get("commission") or 0.0) + float(d.get("fee") or 0.0)
        for d in exit_deals
    )
    swap = sum(float(d.get("swap") or 0.0) for d in exit_deals)
    last_exit = exit_deals[-1]
    first_entry = entry_deals[0] if entry_deals else None
    return {
        "entry_price": first_entry.get("price") if first_entry else None,
        "exit_price": last_exit.get("price"),
        "profit_loss": profit + commission + swap,
        "commission": commission,
        "opened_at": (
            datetime.fromtimestamp(first_entry["time"], tz=timezone.utc)
            if first_entry and first_entry.get("time")
            else None
        ),
        "closed_at": datetime.fromtimestamp(last_exit["time"], tz=timezone.utc),
    }


async def reconcile_once(conn: asyncpg.Connection) -> list[str]:
    outcomes = []
    for row in await pending_trades(conn):
        try:
            adapter = bridge_service.for_platform(row["platform"])
            if row["platform"] == "mt5" and USE_GLOBAL_MT5_BRIDGE:
                credentials = {}
            else:
                credentials = decrypt_credentials(row.get("broker_credentials_encrypted"))
            if credentials:
                credentials.setdefault(
                    "environment",
                    "live" if row.get("environment") == "live" else "practice",
                )
            await adapter.connect(str(row["account_id"]), credentials)
            deals = await adapter.get_position_deals(
                str(row["account_id"]), str(row["broker_order_reference"])
            )
        except Exception as e:  # noqa: BLE001
            outcomes.append(f"bridge error for {row['broker_order_reference']}: {e}")
            continue

        metrics = closed_trade_metrics(deals)
        if metrics is None:
            continue  # position still open

        if row["trade_id"]:
            await conn.execute(
                """
                UPDATE trades
                SET entry_price=COALESCE(entry_price,$2), exit_price=$3,
                    profit_loss=$4, commission=$5,
                    opened_at=COALESCE(opened_at,$6), closed_at=$7
                WHERE id=$1
                """,
                row["trade_id"], metrics["entry_price"], metrics["exit_price"],
                metrics["profit_loss"], metrics["commission"],
                metrics["opened_at"] or row["created_at"], metrics["closed_at"],
            )
        else:
            await conn.execute(
                """
                INSERT INTO trades
                    (id, order_id, entry_price, exit_price, stop_loss, take_profit,
                     profit_loss, commission, opened_at, closed_at)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                """,
                uuid.uuid4(), row["order_id"], metrics["entry_price"], metrics["exit_price"],
                row["stop_loss"], row["take_profit"], metrics["profit_loss"],
                metrics["commission"], metrics["opened_at"] or row["created_at"],
                metrics["closed_at"],
            )
        await conn.execute(
            "UPDATE orders SET status='closed' WHERE id=$1", row["order_id"]
        )
        outcomes.append(
            f"closed {row['broker_order_reference']}: pnl={metrics['profit_loss']:.2f}"
        )
        alerter.send(
            f"NEXUS trade closed: ticket {row['broker_order_reference']} "
            f"P/L {metrics['profit_loss']:+.2f}"
        )
    return outcomes


async def connected_accounts(conn: asyncpg.Connection) -> list[dict]:
    rows = await conn.fetch(
        """
        SELECT id, user_id, platform, environment, broker_credentials_encrypted
        FROM trading_accounts WHERE connection_status = 'connected'
        """
    )
    out = [dict(r) for r in rows]
    if ACCOUNT_ALLOWLIST:
        out = [a for a in out if a["id"] in ACCOUNT_ALLOWLIST]
    return out


async def import_manual_trades(conn: asyncpg.Connection, accounts: list[dict]) -> list[str]:
    """Journal closed broker positions that Nexus never ordered — manual trades.

    Groups account deal history by position; any position with both IN and OUT
    deals whose idempotency key 'manual-<position_id>' is absent gets a
    synthetic order+trade pair so it appears in dashboard stats. Open manual
    positions are skipped — only closed results are meaningful stats.
    """
    outcomes = []
    for account in accounts:
        try:
            adapter = bridge_service.for_platform(account["platform"])
            if account["platform"] == "mt5" and USE_GLOBAL_MT5_BRIDGE:
                credentials = {}
            else:
                credentials = decrypt_credentials(account.get("broker_credentials_encrypted"))
            await adapter.connect(str(account["id"]), credentials)
            endpoint = adapter._sessions.get(str(account["id"])) if hasattr(adapter, "_sessions") else {}
            from execution.adapters import mt5_bridge
            deals = await mt5_bridge.get_deals(
                hours=24 * 30,
                base_url=(endpoint or {}).get("base_url"),
                token=(endpoint or {}).get("token"),
            )
        except Exception as e:  # noqa: BLE001
            outcomes.append(f"manual-import bridge error: {e}")
            continue
        if not deals:
            continue

        positions: dict[int, list[dict]] = {}
        for d in deals:
            pid = d.get("position_id")
            if pid:
                positions.setdefault(int(pid), []).append(d)

        for pid, rows in positions.items():
            entry_rows = sorted((d for d in rows if d.get("entry") in ("IN", "INOUT")), key=lambda d: d.get("time", 0))
            exit_rows = sorted((d for d in rows if d.get("entry") in ("OUT", "OUT_BY", "INOUT")), key=lambda d: d.get("time", 0))
            if not entry_rows or not exit_rows:
                continue  # still open, or balance operation
            key = f"manual-{pid}"
            exists = await conn.fetchval("SELECT 1 FROM orders WHERE idempotency_key = $1", key)
            if exists:
                continue
            # positions Nexus opened are journaled through their real order — skip those
            first = entry_rows[0]
            nexus_order = await conn.fetchval(
                "SELECT 1 FROM orders WHERE broker_order_reference = $1", str(first.get("order") or "")
            )
            if nexus_order:
                continue

            symbol_raw = str(first.get("symbol") or "").upper()
            symbol = symbol_raw if "/" in symbol_raw else (
                f"{symbol_raw[:3]}/{symbol_raw[3:6]}" if len(symbol_raw) >= 6 else symbol_raw
            )
            inst_id = await conn.fetchval("SELECT id FROM instruments WHERE symbol = $1", symbol)
            if inst_id is None:
                outcomes.append(f"manual-import: unknown instrument {symbol} — skipped position {pid}")
                continue

            profit = sum(float(d.get("profit") or 0.0) for d in exit_rows)
            commission = sum(float(d.get("commission") or 0.0) + float(d.get("fee") or 0.0) for d in exit_rows)
            swap = sum(float(d.get("swap") or 0.0) for d in exit_rows)
            side = str(first.get("type") or "BUY").upper()
            volume = float(first.get("volume") or 0.0)
            opened = datetime.fromtimestamp(first["time"], tz=timezone.utc)
            closed = datetime.fromtimestamp(exit_rows[-1]["time"], tz=timezone.utc)
            order_id = uuid.uuid4()
            await conn.execute(
                """
                INSERT INTO orders (id, user_id, account_id, instrument_id, side, volume,
                                    order_type, status, broker_order_reference, idempotency_key, created_at)
                VALUES ($1,$2,$3,$4,$5,$6,'market','closed',$7,$8,$9)
                """,
                order_id, account["user_id"], account["id"], inst_id, side, volume,
                str(pid), key, opened,
            )
            await conn.execute(
                """
                INSERT INTO trades (id, order_id, entry_price, exit_price, profit_loss,
                                    commission, opened_at, closed_at)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
                """,
                uuid.uuid4(), order_id, float(first.get("price") or 0.0),
                float(exit_rows[-1].get("price") or 0.0), profit + commission + swap,
                commission, opened, closed,
            )
            outcomes.append(
                f"manual-import: {side} {volume} {symbol} ticket {pid} pnl={profit + commission + swap:+.2f}"
            )
    return outcomes


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="reconcile once, then exit")
    args = parser.parse_args()
    conn = await asyncpg.connect(_dsn())
    if args.once:
        for line in await reconcile_once(conn):
            print(f"[reconcile] {line}", flush=True)
        for line in await import_manual_trades(conn, await connected_accounts(conn)):
            print(f"[reconcile] {line}", flush=True)
        await conn.close()
        return
    print(f"[reconcile] every {INTERVAL}s")
    while True:
        try:
            if conn.is_closed():
                conn = await asyncpg.connect(_dsn())
            for line in await reconcile_once(conn):
                print(f"[reconcile] {line}", flush=True)
            try:
                for line in await import_manual_trades(conn, await connected_accounts(conn)):
                    print(f"[reconcile] {line}", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"[reconcile] manual-import error: {e}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"[reconcile] error: {e}", flush=True)
        await asyncio.sleep(INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())
