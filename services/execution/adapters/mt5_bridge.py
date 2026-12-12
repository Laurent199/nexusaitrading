"""MT5 bridge adapter — the only component allowed to talk to the bridge.

All order/position traffic between NEXUS and the broker flows through
services/execution/gateway/. The AI engine never calls this directly.
"""

from __future__ import annotations

import httpx

from app.config import get_settings

settings = get_settings()


def _headers() -> dict[str, str]:
    token = settings.mt5_bridge_token
    return {"Authorization": f"Bearer {token}"} if token else {}


async def place_market_order(
    symbol: str,
    side: str,
    volume: float,
    sl: float | None = None,
    tp: float | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict:
    """Send a market order via the bridge. Returns the bridge response."""
    payload = {
        "symbol": symbol.replace("/", ""),
        "side": side.upper(),
        "volume": volume,
        "order_type": "MARKET",
    }
    if sl is not None:
        payload["sl"] = sl
    if tp is not None:
        payload["tp"] = tp
    if client is not None:
        resp = await client.post(f"{settings.mt5_bridge_url}/order", json=payload, headers=_headers())
    else:
        async with httpx.AsyncClient(timeout=15) as c:
            resp = await c.post(f"{settings.mt5_bridge_url}/order", json=payload, headers=_headers())
    resp.raise_for_status()
    return resp.json()


async def close_position(ticket: int, client: httpx.AsyncClient | None = None) -> dict:
    if client is not None:
        resp = await client.post(f"{settings.mt5_bridge_url}/close/{ticket}", headers=_headers())
    else:
        async with httpx.AsyncClient(timeout=15) as c:
            resp = await c.post(f"{settings.mt5_bridge_url}/close/{ticket}", headers=_headers())
    resp.raise_for_status()
    return resp.json()


async def get_positions(client: httpx.AsyncClient | None = None) -> list[dict]:
    if client is not None:
        resp = await client.get(f"{settings.mt5_bridge_url}/positions")
    else:
        async with httpx.AsyncClient(timeout=15) as c:
            resp = await c.get(f"{settings.mt5_bridge_url}/positions")
    resp.raise_for_status()
    return resp.json().get("positions", [])


async def get_historical_data(
    symbol: str,
    timeframe: str,
    limit: int = 500,
    client: httpx.AsyncClient | None = None,
) -> list[dict]:
    path = f"/candles/{symbol.replace('/', '')}/{timeframe.upper()}"
    if client is not None:
        resp = await client.get(f"{settings.mt5_bridge_url}{path}", params={"n": limit})
    else:
        async with httpx.AsyncClient(timeout=15) as c:
            resp = await c.get(f"{settings.mt5_bridge_url}{path}", params={"n": limit})
    resp.raise_for_status()
    return resp.json().get("candles", [])


async def get_spec(symbol: str, client: httpx.AsyncClient | None = None) -> dict | None:
    sym = symbol.replace("/", "")
    try:
        if client is not None:
            resp = await client.get(f"{settings.mt5_bridge_url}/spec/{sym}")
        else:
            async with httpx.AsyncClient(timeout=10) as c:
                resp = await c.get(f"{settings.mt5_bridge_url}/spec/{sym}")
        if resp.status_code == 200:
            return resp.json()
    except httpx.HTTPError:
        return None
    return None


async def get_position_deals(position_id: int, client: httpx.AsyncClient | None = None) -> list[dict]:
    try:
        if client is not None:
            resp = await client.get(f"{settings.mt5_bridge_url}/deals/{position_id}")
        else:
            async with httpx.AsyncClient(timeout=15) as c:
                resp = await c.get(f"{settings.mt5_bridge_url}/deals/{position_id}")
        if resp.status_code == 200:
            return resp.json().get("deals", [])
    except httpx.HTTPError:
        return []
    return []


async def get_deals(hours: int = 24 * 30, client: httpx.AsyncClient | None = None) -> list[dict]:
    """Recent deal history (entries + exits) for stats/reconciliation."""
    try:
        if client is not None:
            resp = await client.get(f"{settings.mt5_bridge_url}/deals", params={"hours": hours})
        else:
            async with httpx.AsyncClient(timeout=15) as c:
                resp = await c.get(f"{settings.mt5_bridge_url}/deals", params={"hours": hours})
        if resp.status_code == 200:
            return resp.json().get("deals", [])
    except httpx.HTTPError:
        pass
    return []


async def get_account(client: httpx.AsyncClient | None = None) -> dict | None:
    """Full account info from /account; falls back to /health's summary."""
    try:
        if client is not None:
            resp = await client.get(f"{settings.mt5_bridge_url}/account")
            if resp.status_code == 404:
                resp = await client.get(f"{settings.mt5_bridge_url}/health")
                if resp.status_code == 200:
                    return resp.json().get("account")
                return None
        else:
            async with httpx.AsyncClient(timeout=10) as c:
                resp = await c.get(f"{settings.mt5_bridge_url}/account")
                if resp.status_code == 404:
                    resp = await c.get(f"{settings.mt5_bridge_url}/health")
                    if resp.status_code == 200:
                        return resp.json().get("account")
                    return None
        if resp.status_code == 200:
            data = resp.json()
            return data.get("account") if "account" in data else data
    except httpx.HTTPError:
        return None
    return None


async def get_quote(symbol: str, client: httpx.AsyncClient | None = None) -> dict | None:
    sym = symbol.replace("/", "")
    try:
        if client is not None:
            resp = await client.get(f"{settings.mt5_bridge_url}/quote/{sym}")
        else:
            async with httpx.AsyncClient(timeout=10) as c:
                resp = await c.get(f"{settings.mt5_bridge_url}/quote/{sym}")
        if resp.status_code == 200:
            return resp.json()
    except httpx.HTTPError:
        return None
    return None
