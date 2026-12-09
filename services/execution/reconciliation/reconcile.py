"""Reconciliation — compare DB orders against live broker state.

Run periodically (cron/loop). For every non-terminal order with a
broker reference, verify the broker still knows about it; flag drift
into risk_events. Sprint 5 scope: positions-level reconciliation.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

_SERVICES = Path(__file__).resolve().parents[2]
if str(_SERVICES) not in sys.path:
    sys.path.insert(0, str(_SERVICES))

logger = logging.getLogger("nexus.reconciliation")


async def reconcile_once() -> dict:
    """Fetch broker positions and return them for comparison.

    Full DB-side matching lands once Trade rows are populated by the
    gateway; this entry point is intentionally small for Sprint 5.
    """
    from execution.adapters import mt5_bridge

    try:
        positions = await mt5_bridge.get_positions()
    except Exception as e:  # noqa: BLE001
        logger.warning("reconcile: bridge unreachable: %s", e)
        return {"ok": False, "error": str(e), "positions": []}
    return {"ok": True, "positions": positions}


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    interval = 60
    while True:
        result = await reconcile_once()
        logger.info("reconcile: %s positions", len(result.get("positions", [])))
        await asyncio.sleep(interval)


if __name__ == "__main__":
    asyncio.run(main())
