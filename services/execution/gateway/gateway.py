"""Execution gateway — single dispatch point for all broker orders.

Flow: API validates risk -> creates Order row (status=pending,
idempotency_key set) -> gateway.dispatch() -> bridge -> broker.
Status transitions: pending -> submitted -> filled | rejected.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import httpx

# services/ is not a package on sys.path when imported from apps/api
_SERVICES = Path(__file__).resolve().parents[2]
if str(_SERVICES) not in sys.path:
    sys.path.insert(0, str(_SERVICES))

from execution.adapters import mt5_bridge  # noqa: E402

logger = logging.getLogger("nexus.execution")


class DispatchResult:
    def __init__(self, ok: bool, broker_ref: str | None = None, price: float | None = None, error: str | None = None):
        self.ok = ok
        self.broker_ref = broker_ref
        self.price = price
        self.error = error


async def dispatch_market_order(
    symbol: str,
    side: str,
    volume: float,
    sl: float | None = None,
    tp: float | None = None,
) -> DispatchResult:
    """Dispatch one market order. Raises nothing — always returns DispatchResult."""
    try:
        out = await mt5_bridge.place_market_order(symbol, side, volume, sl, tp)
    except httpx.HTTPStatusError as e:
        detail = e.response.text[:300] if e.response is not None else str(e)
        logger.warning("bridge rejected order: %s", detail)
        return DispatchResult(ok=False, error=detail)
    except httpx.HTTPError as e:
        logger.warning("bridge unreachable: %s", e)
        return DispatchResult(ok=False, error=f"bridge unreachable: {e}")

    ref = str(out.get("order") or out.get("deal") or "") or None
    price = out.get("price")
    if out.get("ok"):
        return DispatchResult(ok=True, broker_ref=ref, price=price)
    return DispatchResult(ok=False, broker_ref=ref, error=out.get("comment") or f"retcode {out.get('retcode')}")


async def dispatch_close(ticket: int) -> DispatchResult:
    try:
        out = await mt5_bridge.close_position(ticket)
    except httpx.HTTPStatusError as e:
        detail = e.response.text[:300] if e.response is not None else str(e)
        return DispatchResult(ok=False, error=detail)
    except httpx.HTTPError as e:
        return DispatchResult(ok=False, error=f"bridge unreachable: {e}")
    if out.get("ok"):
        return DispatchResult(ok=True, broker_ref=str(out.get("deal") or "") or None, price=out.get("price"))
    return DispatchResult(ok=False, error=out.get("comment") or f"retcode {out.get('retcode')}")
