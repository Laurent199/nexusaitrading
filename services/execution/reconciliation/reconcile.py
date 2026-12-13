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
import os
import sys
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

INTERVAL = int(os.environ.get("RECONCILE_INTERVAL", "60"))


def _dsn() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")


async def pending_trades(conn: asyncpg.Connection) -> list[dict]:
    rows = await conn.fetch(
        """
         SELECT o.id AS order_id, o.broker_order_reference, o.account_id,
             ta.platform, ta.environment, ta.broker_credentials_encrypted, t.id AS trade_id
        FROM orders o
        JOIN trades t ON t.order_id = o.id
         JOIN trading_accounts ta ON ta.id = o.account_id
        WHERE o.broker_order_reference IS NOT NULL
          AND t.profit_loss IS NULL
          AND t.closed_at IS NULL
        """
    )
    return [dict(r) for r in rows]


async def reconcile_once(conn: asyncpg.Connection) -> list[str]:
    outcomes = []
    for row in await pending_trades(conn):
        try:
            adapter = bridge_service.for_platform(row["platform"])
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

        out_deals = [d for d in deals if d["entry"] in ("OUT", "OUT_BY", "INOUT")]
        if not out_deals:
            continue  # position still open

        # Net result across all closing deals
        profit = sum(d["profit"] for d in out_deals)
        commission = sum(d["commission"] + d.get("fee", 0.0) for d in out_deals)
        swap = sum(d["swap"] for d in out_deals)
        last = out_deals[-1]
        closed_at = datetime.fromtimestamp(last["time"], tz=timezone.utc)

        await conn.execute(
            """
            UPDATE trades
            SET exit_price=$2, profit_loss=$3, commission=$4, closed_at=$5
            WHERE id=$1
            """,
            row["trade_id"], last["price"], profit + commission + swap,
            commission, closed_at,
        )
        await conn.execute(
            "UPDATE orders SET status='closed' WHERE id=$1", row["order_id"]
        )
        outcomes.append(
            f"closed {row['broker_order_reference']}: pnl={profit + commission + swap:.2f}"
        )
    return outcomes


async def main() -> None:
    conn = await asyncpg.connect(_dsn())
    print(f"[reconcile] every {INTERVAL}s")
    while True:
        try:
            for line in await reconcile_once(conn):
                print(f"[reconcile] {line}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"[reconcile] error: {e}", flush=True)
        await asyncio.sleep(INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())
