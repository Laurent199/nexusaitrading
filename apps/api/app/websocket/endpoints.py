"""WebSocket endpoints.

Public channels: markets, signals (market data is not sensitive).
Authenticated channels: trading, notifications — require ?token=<jwt>.
"""

import asyncio
import json

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.security import decode_access_token
from app.websocket.manager import CHANNELS, manager

router = APIRouter()

PUBLIC_CHANNELS = {"markets", "signals"}


async def _endpoint(ws: WebSocket, channel: str, token: str | None) -> None:
    if channel not in CHANNELS:
        await ws.close(code=4404)
        return
    if channel not in PUBLIC_CHANNELS:
        payload = decode_access_token(token or "")
        if payload is None:
            await ws.close(code=4401)
            return
    await ws.accept()
    queue = await manager.connect(channel)
    try:
        # Initial state snapshot, then live updates
        if channel in ("signals", "markets"):
            await _send_snapshot(ws, channel)
        else:
            await ws.send_text(json.dumps({"type": "ready", "channel": channel}))

        while True:
            try:
                message = await asyncio.wait_for(queue.get(), timeout=30)
                await ws.send_text(message)
            except asyncio.TimeoutError:
                await ws.send_text(json.dumps({"type": "ping"}))
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(channel, queue)


async def _send_snapshot(ws: WebSocket, channel: str) -> None:
    from app.dependencies import SessionLocal
    from app.services import market_service, signal_service

    async with SessionLocal() as db:
        if channel == "signals":
            signals = await signal_service.latest_signals(db, limit=20)
            payload = {"type": "signals", "data": [s.model_dump(mode="json") for s in signals]}
        else:
            try:
                instruments = await market_service.list_instruments(db)
            except Exception:
                instruments = market_service.FALLBACK_INSTRUMENTS
            quotes = []
            for inst in instruments:
                q = await market_service.get_quote(inst.symbol)
                quotes.append(q.model_dump(mode="json"))
            payload = {"type": "quotes", "data": quotes}
    await ws.send_text(json.dumps(payload, default=str))


@router.websocket("/ws/{channel}")
async def websocket_endpoint(ws: WebSocket, channel: str, token: str | None = Query(default=None)):
    await _endpoint(ws, channel, token)
