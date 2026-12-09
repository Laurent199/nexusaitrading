"""Twelve Data external market-data provider.

Reference-price feed for forex and metals. Docs:
https://twelvedata.com/docs

Endpoints used:
  GET /quote?symbol=EUR/USD&apikey=...
  GET /time_series?symbol=EUR/USD&interval=5min&outputsize=500&apikey=...
"""

from datetime import datetime, timezone

import httpx

BASE_URL = "https://api.twelvedata.com"

# NEXUS timeframe -> Twelve Data interval
INTERVALS = {
    "M1": "1min",
    "M5": "5min",
    "M15": "15min",
    "M30": "30min",
    "H1": "1h",
    "H4": "4h",
    "D1": "1day",
}


class TwelveDataProvider:
    name = "twelve-data"
    provider_type = "external"

    def __init__(self, api_key: str, timeout: float = 15.0):
        self.api_key = api_key
        self._client = httpx.AsyncClient(base_url=BASE_URL, timeout=timeout)

    async def connect(self) -> None:
        pass  # stateless API

    async def disconnect(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, **params) -> dict:
        resp = await self._client.get(path, params={**params, "apikey": self.api_key})
        resp.raise_for_status()
        data = resp.json()
        if data.get("status") == "error" or "code" in data and data.get("message"):
            raise RuntimeError(f"Twelve Data error: {data.get('message') or data.get('code')}")
        return data

    async def get_quote(self, symbol: str) -> dict:
        data = await self._get("/quote", symbol=symbol)
        price = float(data["close"])
        return {
            "symbol": symbol.upper(),
            "bid": price,
            "ask": price,
            "last": price,
            "timestamp": datetime.now(timezone.utc),
            "source": self.name,
            "raw": data,
        }

    async def get_candles(self, symbol: str, timeframe: str, count: int = 500) -> list[dict]:
        interval = INTERVALS.get(timeframe.upper())
        if interval is None:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        data = await self._get(
            "/time_series",
            symbol=symbol,
            interval=interval,
            outputsize=min(count, 5000),
            timezone="UTC",
            format="JSON",
        )
        return [
            {
                "symbol": symbol.upper(),
                "timeframe": timeframe.upper(),
                "open_time": datetime.fromisoformat(v["datetime"]).replace(tzinfo=timezone.utc),
                "open": float(v["open"]),
                "high": float(v["high"]),
                "low": float(v["low"]),
                "close": float(v["close"]),
                "tick_volume": int(float(v.get("volume") or 0)),
                "source": self.name,
            }
            for v in reversed(data.get("values", []))
        ]

    async def health(self) -> dict:
        try:
            await self._get("/api_status")
            return {"provider": self.name, "ok": True}
        except Exception as e:
            return {"provider": self.name, "ok": False, "error": str(e)}
