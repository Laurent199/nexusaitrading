"""Concrete platform adapters implementing the normalized bridge contract."""

from __future__ import annotations

from typing import Any, Mapping

from execution.adapters import mt5_bridge
from execution.adapters.broker import BrokerInterface
from execution.adapters.http_bridge import HttpBridgeAdapter
from execution.adapters.oanda import OandaAdapter as _OandaRestAdapter


class MT5Adapter(BrokerInterface):
    platform = "mt5"

    async def connect(
        self, account_id: str, credentials: Mapping[str, str] | None = None
    ) -> dict[str, Any]:
        account = await mt5_bridge.get_account()
        if account is None:
            raise RuntimeError("MT5 bridge is unavailable")
        expected = (credentials or {}).get("account_number")
        actual = account.get("login")
        if expected and actual and str(expected) != str(actual):
            raise RuntimeError("MT5 terminal is connected to a different account")
        expected_server = (credentials or {}).get("server")
        actual_server = account.get("server")
        if expected_server and actual_server and expected_server.casefold() != str(actual_server).casefold():
            raise RuntimeError("MT5 terminal is connected to a different broker server")
        return account

    async def disconnect(self, account_id: str) -> None:
        # The local terminal session is managed by its operator, not the web API.
        return None

    async def get_account_info(self, account_id: str) -> dict[str, Any] | None:
        return await mt5_bridge.get_account()

    async def get_positions(self, account_id: str) -> list[dict[str, Any]]:
        return await mt5_bridge.get_positions()

    async def place_order(
        self,
        account_id: str,
        symbol: str,
        side: str,
        volume: float,
        sl: float | None = None,
        tp: float | None = None,
    ) -> dict[str, Any]:
        return await mt5_bridge.place_market_order(symbol, side, volume, sl, tp)

    async def close_position(self, account_id: str, position_id: str) -> dict[str, Any]:
        return await mt5_bridge.close_position(int(position_id))

    async def get_historical_data(
        self, account_id: str, symbol: str, timeframe: str, limit: int
    ) -> list[dict[str, Any]]:
        return await mt5_bridge.get_historical_data(symbol, timeframe, limit)

    async def get_quote(self, account_id: str, symbol: str) -> dict[str, Any] | None:
        return await mt5_bridge.get_quote(symbol)

    async def get_spec(self, symbol: str) -> dict[str, Any] | None:
        return await mt5_bridge.get_spec(symbol)

    async def get_position_deals(
        self, account_id: str, position_id: str
    ) -> list[dict[str, Any]]:
        return await mt5_bridge.get_position_deals(int(position_id))


class MT4Adapter(HttpBridgeAdapter):
    def __init__(self, base_url: str, token: str = ""):
        super().__init__("mt4", base_url, token)


class CTraderAdapter(HttpBridgeAdapter):
    def __init__(self, base_url: str, token: str = ""):
        super().__init__("ctrader", base_url, token)


class InteractiveBrokersAdapter(HttpBridgeAdapter):
    def __init__(self, base_url: str, token: str = ""):
        super().__init__("ibkr", base_url, token)


class OandaAdapter(_OandaRestAdapter):
    """OANDA v20 — talks REST directly with the user's own API token."""