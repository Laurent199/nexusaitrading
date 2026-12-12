"""Normalized HTTP contract used by platform-specific bridge services."""

from __future__ import annotations

from typing import Any, Mapping
from urllib.parse import quote

import httpx

from execution.adapters.broker import BrokerInterface


class HttpBridgeAdapter(BrokerInterface):
    def __init__(self, platform: str, base_url: str, token: str = ""):
        self.platform = platform
        self.base_url = base_url.rstrip("/")
        self.token = token

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.request(
                method,
                f"{self.base_url}{path}",
                json=json_body,
                params=params,
                headers=self.headers,
            )
        response.raise_for_status()
        if response.status_code == 204 or not response.content:
            return {}
        return response.json()

    def _account_path(self, account_id: str, suffix: str) -> str:
        return f"/accounts/{quote(str(account_id), safe='')}/{suffix.lstrip('/')}"

    async def connect(
        self, account_id: str, credentials: Mapping[str, str] | None = None
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            self._account_path(account_id, "connect"),
            json_body={"credentials": dict(credentials or {})},
        )

    async def disconnect(self, account_id: str) -> None:
        await self._request("POST", self._account_path(account_id, "disconnect"))

    async def get_account_info(self, account_id: str) -> dict[str, Any] | None:
        return await self._request("GET", self._account_path(account_id, "account"))

    async def get_positions(self, account_id: str) -> list[dict[str, Any]]:
        result = await self._request("GET", self._account_path(account_id, "positions"))
        return list(result.get("positions", []))

    async def place_order(
        self,
        account_id: str,
        symbol: str,
        side: str,
        volume: float,
        sl: float | None = None,
        tp: float | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "symbol": symbol,
            "side": side.upper(),
            "volume": volume,
            "order_type": "MARKET",
        }
        if sl is not None:
            body["sl"] = sl
        if tp is not None:
            body["tp"] = tp
        return await self._request(
            "POST", self._account_path(account_id, "orders"), json_body=body
        )

    async def close_position(self, account_id: str, position_id: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            self._account_path(account_id, f"positions/{quote(str(position_id), safe='')}/close"),
        )

    async def get_historical_data(
        self, account_id: str, symbol: str, timeframe: str, limit: int
    ) -> list[dict[str, Any]]:
        result = await self._request(
            "GET",
            self._account_path(account_id, f"historical/{quote(symbol, safe='')}"),
            params={"timeframe": timeframe, "limit": limit},
        )
        return list(result.get("candles", []))

    async def get_quote(self, account_id: str, symbol: str) -> dict[str, Any] | None:
        return await self._request(
            "GET", self._account_path(account_id, f"quotes/{quote(symbol, safe='')}")
        )

    async def get_spec(self, symbol: str) -> dict[str, Any] | None:
        return await self._request("GET", f"/symbols/{quote(symbol, safe='')}/spec")

    async def get_position_deals(
        self, account_id: str, position_id: str
    ) -> list[dict[str, Any]]:
        result = await self._request(
            "GET",
            self._account_path(
                account_id,
                f"positions/{quote(str(position_id), safe='')}/deals",
            ),
        )
        return list(result.get("deals", []))