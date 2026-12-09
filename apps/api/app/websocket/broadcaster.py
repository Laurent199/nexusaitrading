"""Broadcaster: polls the DB/feed and publishes updates to WS channels.

Runs as an asyncio task inside the API process. Services (collector,
predictor, evaluator) run out-of-process, so the API observes their
results via the database rather than receiving direct events.
"""

import asyncio
import json

from app.dependencies import SessionLocal
from app.services import market_service, signal_service

SIGNAL_INTERVAL = 20   # seconds
QUOTE_INTERVAL = 60    # seconds — Twelve Data free tier is ~8 credits/min

_last_signals: dict[str, str] = {}
_last_quotes: dict[str, str] = {}


async def _publish_signals() -> None:
    from app.websocket.manager import manager

    async with SessionLocal() as db:
        signals = await signal_service.latest_signals(db, limit=20)
    payload = [s.model_dump(mode="json") for s in signals]
    fingerprint = json.dumps(payload, sort_keys=True, default=str)
    if fingerprint != _last_signals.get("fp"):
        _last_signals["fp"] = fingerprint
        await manager.publish("signals", {"type": "signals", "data": payload})


async def _publish_quotes() -> None:
    from app.websocket.manager import manager

    async with SessionLocal() as db:
        try:
            instruments = await market_service.list_instruments(db)
        except Exception:
            instruments = market_service.FALLBACK_INSTRUMENTS
    quotes = []
    for inst in instruments:
        q = await market_service.get_quote(inst.symbol)
        quotes.append(q.model_dump(mode="json"))
    fingerprint = json.dumps(quotes, sort_keys=True, default=str)
    if fingerprint != _last_quotes.get("fp"):
        _last_quotes["fp"] = fingerprint
        await manager.publish("markets", {"type": "quotes", "data": quotes})


async def broadcaster_loop() -> None:
    """Runs forever; publishes on change only."""
    while True:
        try:
            await _publish_signals()
        except Exception:
            pass
        await asyncio.sleep(SIGNAL_INTERVAL)
        try:
            await _publish_quotes()
        except Exception:
            pass
        await asyncio.sleep(max(0, QUOTE_INTERVAL - SIGNAL_INTERVAL))
