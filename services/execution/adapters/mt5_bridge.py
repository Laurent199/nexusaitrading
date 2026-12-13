"""MT5 bridge adapter — the only component allowed to talk to the bridge.

All order/position traffic between NEXUS and the broker flows through
services/execution/gateway/. The AI engine never calls this directly.

Each function accepts optional ``base_url``/``token`` overrides so a
per-account bridge session (stored by MT5Adapter.connect) can route to a
user-supplied bridge instance. When omitted, the server-global
MT5_BRIDGE_URL / MT5_BRIDGE_TOKEN settings are used.
"""

from __future__ import annotations

import httpx

from app.config import get_settings

settings = get_settings()


def _target(base_url: str | None, token: str | None) -> tuple[str, dict[str, str]]:
    url = (base_url or settings.mt5_bridge_url).rstrip("/")
    tok = token if token is not None else settings.mt5_bridge_token
    return url, ({"Authorization": f"Bearer {tok}"} if tok else {})


async def connect_account(
    account_number: str,
    password: str,
    server: str,
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    token: str | None = None,
) -> dict:
    """Ask the on-terminal MT5/FTMO bridge to log into the supplied account."""
    url, headers = _target(base_url, token)
    payload = {
        "account_number": account_number,
        "password": password,
        "server": server,
    }
    if client is not None:
        resp = await client.post(f"{url}/connect", json=payload, headers=headers)
    else:
        async with httpx.AsyncClient(timeout=20) as c:
            resp = await c.post(f"{url}/connect", json=payload, headers=headers)
    resp.raise_for_status()
    return resp.json()


async def place_market_order(
    symbol: str,
    side: str,
    volume: float,
    sl: float | None = None,
    tp: float | None = None,
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    token: str | None = None,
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
    url, headers = _target(base_url, token)
    if client is not None:
        resp = await client.post(f"{url}/order", json=payload, headers=headers)
    else:
        async with httpx.AsyncClient(timeout=15) as c:
            resp = await c.post(f"{url}/order", json=payload, headers=headers)
    resp.raise_for_status()
    return resp.json()


async def close_position(
    ticket: int,
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    token: str | None = None,
) -> dict:
    url, headers = _target(base_url, token)
    if client is not None:
        resp = await client.post(f"{url}/close/{ticket}", headers=headers)
    else:
        async with httpx.AsyncClient(timeout=15) as c:
            resp = await c.post(f"{url}/close/{ticket}", headers=headers)
    resp.raise_for_status()
    return resp.json()


async def get_positions(
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    token: str | None = None,
) -> list[dict]:
    url, headers = _target(base_url, token)
    if client is not None:
        resp = await client.get(f"{url}/positions", headers=headers)
    else:
        async with httpx.AsyncClient(timeout=15) as c:
            resp = await c.get(f"{url}/positions", headers=headers)
    resp.raise_for_status()
    return resp.json().get("positions", [])


async def get_historical_data(
    symbol: str,
    timeframe: str,
    limit: int = 500,
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    token: str | None = None,
) -> list[dict]:
    path = f"/candles/{symbol.replace('/', '')}/{timeframe.upper()}"
    url, headers = _target(base_url, token)
    if client is not None:
        resp = await client.get(f"{url}{path}", params={"n": limit}, headers=headers)
    else:
        async with httpx.AsyncClient(timeout=15) as c:
            resp = await c.get(f"{url}{path}", params={"n": limit}, headers=headers)
    resp.raise_for_status()
    return resp.json().get("candles", [])


async def get_spec(
    symbol: str,
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    token: str | None = None,
) -> dict | None:
    sym = symbol.replace("/", "")
    url, headers = _target(base_url, token)
    try:
        if client is not None:
            resp = await client.get(f"{url}/spec/{sym}", headers=headers)
        else:
            async with httpx.AsyncClient(timeout=10) as c:
                resp = await c.get(f"{url}/spec/{sym}", headers=headers)
        if resp.status_code == 200:
            return resp.json()
    except httpx.HTTPError:
        return None
    return None


async def get_position_deals(
    position_id: int,
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    token: str | None = None,
) -> list[dict]:
    url, headers = _target(base_url, token)
    try:
        if client is not None:
            resp = await client.get(f"{url}/deals/{position_id}", headers=headers)
        else:
            async with httpx.AsyncClient(timeout=15) as c:
                resp = await c.get(f"{url}/deals/{position_id}", headers=headers)
        if resp.status_code == 200:
            return resp.json().get("deals", [])
    except httpx.HTTPError:
        return []
    return []


async def get_deals(
    hours: int = 24 * 30,
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    token: str | None = None,
) -> list[dict]:
    """Recent deal history (entries + exits) for stats/reconciliation."""
    url, headers = _target(base_url, token)
    try:
        if client is not None:
            resp = await client.get(f"{url}/deals", params={"hours": hours}, headers=headers)
        else:
            async with httpx.AsyncClient(timeout=15) as c:
                resp = await c.get(f"{url}/deals", params={"hours": hours}, headers=headers)
        if resp.status_code == 200:
            return resp.json().get("deals", [])
    except httpx.HTTPError:
        pass
    return []


async def get_account(
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    token: str | None = None,
) -> dict | None:
    """Full account info from /account; falls back to /health's summary."""
    url, headers = _target(base_url, token)
    try:
        if client is not None:
            resp = await client.get(f"{url}/account", headers=headers)
            if resp.status_code == 404:
                resp = await client.get(f"{url}/health", headers=headers)
                if resp.status_code == 200:
                    return resp.json().get("account")
                return None
        else:
            async with httpx.AsyncClient(timeout=10) as c:
                resp = await c.get(f"{url}/account", headers=headers)
                if resp.status_code == 404:
                    resp = await c.get(f"{url}/health", headers=headers)
                    if resp.status_code == 200:
                        return resp.json().get("account")
                    return None
        if resp.status_code == 200:
            data = resp.json()
            return data.get("account") if "account" in data else data
    except httpx.HTTPError:
        return None
    return None


async def get_quote(
    symbol: str,
    client: httpx.AsyncClient | None = None,
    base_url: str | None = None,
    token: str | None = None,
) -> dict | None:
    sym = symbol.replace("/", "")
    url, headers = _target(base_url, token)
    try:
        if client is not None:
            resp = await client.get(f"{url}/quote/{sym}", headers=headers)
        else:
            async with httpx.AsyncClient(timeout=10) as c:
                resp = await c.get(f"{url}/quote/{sym}", headers=headers)
        if resp.status_code == 200:
            return resp.json()
    except httpx.HTTPError:
        return None
    return None
