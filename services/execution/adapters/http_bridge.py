"""Normalized HTTP contract used by platform-specific bridge services."""

from __future__ import annotations

from typing import Any, Mapping
from urllib.parse import quote

import httpx

from execution.adapters.broker import BrokerInterface


class HttpBridgeAdapter(BrokerInterface):
    # account_id (NEXUS UUID str) -> {"base_url", "token"} for user-supplied
    # bridge instances captured at connect() time. Accounts without a session
    # fall back to the instance-level base_url/token (server env config).
    _sessions: dict[str, dict[str, str]] = {}

    def __init__(self, platform: str, base_url: str = "", token: str = ""):
        self.platform = platform
        self.base_url = base_url.rstrip("/")
        self.token = token

    @classmethod
    def _endpoint(cls, account_id: str, default_url: str, default_token: str) -> tuple[str, str]:
        sess = cls._sessions.get(str(account_id))
        if sess is not None:
            return sess.get("base_url", ""), sess.get("token", "")
        return default_url, default_token

    def _headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"} if token else {}

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        account_id: str | None = None,
    ) -> dict[str, Any]:
        base_url, token = (
            self._endpoint(account_id, self.base_url, self.token)
            if account_id is not None
            else (self.base_url, self.token)
        )
        if not base_url:
            raise RuntimeError(
                f"{self.platform.upper()} bridge URL is not configured — "
                "supply bridge_url in the account credentials or set the "
                "server-side broker bridge map"
            )
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.request(
                method,
                f"{base_url}{path}",
                json=json_body,
                params=params,
                headers=self._headers(token),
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
        creds = dict(credentials or {})
        bridge_url = (creds.get("bridge_url") or "").strip()
        bridge_token = (creds.get("bridge_token") or "").strip()
        if bridge_url:
            self._sessions[str(account_id)] = {
                "base_url": bridge_url.rstrip("/"),
                "token": bridge_token,
            }
        else:
            self._sessions.pop(str(account_id), None)
        return await self._request(
            "POST",
            self._account_path(account_id, "connect"),
            json_body={"credentials": creds},
            account_id=account_id,
        )

    async def disconnect(self, account_id: str) -> None:
        await self._request("POST", self._account_path(account_id, "disconnect"), account_id=account_id)

    async def get_account_info(self, account_id: str) -> dict[str, Any] | None:
        return await self._request("GET", self._account_path(account_id, "account"), account_id=account_id)

    async def get_positions(self, account_id: str) -> list[dict[str, Any]]:
        result = await self._request("GET", self._account_path(account_id, "positions"), account_id=account_id)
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
            "POST", self._account_path(account_id, "orders"), json_body=body, account_id=account_id
        )

    async def close_position(self, account_id: str, position_id: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            self._account_path(account_id, f"positions/{quote(str(position_id), safe='')}/close"),
            account_id=account_id,
        )

    async def get_historical_data(
        self, account_id: str, symbol: str, timeframe: str, limit: int
    ) -> list[dict[str, Any]]:
        result = await self._request(
            "GET",
            self._account_path(account_id, f"historical/{quote(symbol, safe='')}"),
            params={"timeframe": timeframe, "limit": limit},
            account_id=account_id,
        )
        return list(result.get("candles", []))

    async def get_quote(self, account_id: str, symbol: str) -> dict[str, Any] | None:
        return await self._request(
            "GET", self._account_path(account_id, f"quotes/{quote(symbol, safe='')}"), account_id=account_id
        )

    async def get_spec(self, symbol: str) -> dict[str, Any] | None:
        # Instrument metadata endpoint has no account scope — uses the
        # instance-level bridge (server config). Returns None when unset.
        if not self.base_url:
            return None
        try:
            return await self._request("GET", f"/symbols/{quote(symbol, safe='')}/spec")
        except Exception:
            return None

    async def get_position_deals(
        self, account_id: str, position_id: str
    ) -> list[dict[str, Any]]:
        result = await self._request(
            "GET",
            self._account_path(
                account_id,
                f"positions/{quote(str(position_id), safe='')}/deals",
            ),
            account_id=account_id,
        )
        return list(result.get("deals", []))
