"""MT5 market-data provider.

Talks to the local MT5 Python bridge over HTTP and returns normalized
records. Every record is tagged source="mt5" — prices are never merged
with external feeds.
"""

from datetime import datetime, timezone

import httpx


class Mt5Provider:
    name = "mt5-bridge"
    provider_type = "mt5"

    def __init__(self, base_url: str, token: str = "", timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout,
        )

    async def connect(self) -> None:
        resp = await self._client.get("/health")
        resp.raise_for_status()

    async def disconnect(self) -> None:
        await self._client.aclose()

    async def get_candles(self, symbol: str, timeframe: str, count: int = 500) -> list[dict]:
        resp = await self._client.get(
            f"/candles/{symbol}/{timeframe}", params={"n": count}
        )
        resp.raise_for_status()
        return [
            {
                "symbol": symbol.upper(),
                "timeframe": timeframe.upper(),
                "open_time": datetime.fromtimestamp(c["time"], tz=timezone.utc),
                "open": c["open"],
                "high": c["high"],
                "low": c["low"],
                "close": c["close"],
                "tick_volume": c["tick_volume"],
                "source": self.name,
            }
            for c in resp.json()["candles"]
        ]

    async def get_tick(self, symbol: str) -> dict:
        resp = await self._client.get(f"/quote/{symbol}")
        resp.raise_for_status()
        data = resp.json()
        return {
            "symbol": symbol.upper(),
            "bid": data["bid"],
            "ask": data["ask"],
            "timestamp": datetime.fromtimestamp(data["time"], tz=timezone.utc),
            "source": self.name,
        }

    async def health(self) -> dict:
        resp = await self._client.get("/health")
        return {"provider": self.name, "ok": resp.status_code == 200}
