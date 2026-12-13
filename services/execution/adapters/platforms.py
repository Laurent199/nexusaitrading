"""Concrete platform adapters implementing the normalized bridge contract."""

from __future__ import annotations

from typing import Any, Mapping

from execution.adapters import mt5_bridge
from execution.adapters.broker import BrokerInterface
from execution.adapters.http_bridge import HttpBridgeAdapter
from execution.adapters.oanda import OandaAdapter as _OandaRestAdapter


class MT5Adapter(BrokerInterface):
    platform = "mt5"

    # account_id (NEXUS UUID str) -> {"base_url", "token"} for user-supplied
    # bridge instances. Accounts without a session fall back to the
    # server-global MT5_BRIDGE_URL / MT5_BRIDGE_TOKEN settings.
    _sessions: dict[str, dict[str, str]] = {}

    @classmethod
    def _endpoint(cls, account_id: str) -> dict[str, str | None]:
        sess = cls._sessions.get(str(account_id))
        if sess is None:
            return {"base_url": None, "token": None}
        return {"base_url": sess.get("base_url"), "token": sess.get("token")}

    async def connect(
        self, account_id: str, credentials: Mapping[str, str] | None = None
    ) -> dict[str, Any]:
        creds = dict(credentials or {})
        bridge_url = (creds.get("bridge_url") or "").strip() or None
        bridge_token = (creds.get("bridge_token") or "").strip() or None
        if bridge_url:
            self._sessions[str(account_id)] = {
                "base_url": bridge_url.rstrip("/"),
                "token": bridge_token or "",
            }
        else:
            self._sessions.pop(str(account_id), None)
        endpoint = self._endpoint(account_id)
        account = await mt5_bridge.get_account(
            base_url=endpoint["base_url"], token=endpoint["token"]
        )
        if account is None:
            if bridge_url:
                raise RuntimeError(
                    f"MT5 bridge at {bridge_url} is unreachable or rejected the token"
                )
            raise RuntimeError("MT5 bridge is unavailable")
        expected = creds.get("account_number")
        actual = account.get("login")
        if expected and actual and str(expected) != str(actual):
            raise RuntimeError("MT5 terminal is connected to a different account")
        expected_server = creds.get("server")
        actual_server = account.get("server")
        if expected_server and actual_server and expected_server.casefold() != str(actual_server).casefold():
            raise RuntimeError("MT5 terminal is connected to a different broker server")
        return account

    async def disconnect(self, account_id: str) -> None:
        # The local terminal session is managed by its operator, not the web API.
        # Keep the bridge endpoint mapping so later calls still route correctly.
        return None

    async def get_account_info(self, account_id: str) -> dict[str, Any] | None:
        endpoint = self._endpoint(account_id)
        return await mt5_bridge.get_account(
            base_url=endpoint["base_url"], token=endpoint["token"]
        )

    async def get_positions(self, account_id: str) -> list[dict[str, Any]]:
        endpoint = self._endpoint(account_id)
        return await mt5_bridge.get_positions(
            base_url=endpoint["base_url"], token=endpoint["token"]
        )

    async def place_order(
        self,
        account_id: str,
        symbol: str,
        side: str,
        volume: float,
        sl: float | None = None,
        tp: float | None = None,
    ) -> dict[str, Any]:
        endpoint = self._endpoint(account_id)
        return await mt5_bridge.place_market_order(
            symbol, side, volume, sl, tp,
            base_url=endpoint["base_url"], token=endpoint["token"],
        )

    async def close_position(self, account_id: str, position_id: str) -> dict[str, Any]:
        endpoint = self._endpoint(account_id)
        return await mt5_bridge.close_position(
            int(position_id),
            base_url=endpoint["base_url"], token=endpoint["token"],
        )

    async def get_historical_data(
        self, account_id: str, symbol: str, timeframe: str, limit: int
    ) -> list[dict[str, Any]]:
        endpoint = self._endpoint(account_id)
        return await mt5_bridge.get_historical_data(
            symbol, timeframe, limit,
            base_url=endpoint["base_url"], token=endpoint["token"],
        )

    async def get_quote(self, account_id: str, symbol: str) -> dict[str, Any] | None:
        endpoint = self._endpoint(account_id)
        return await mt5_bridge.get_quote(
            symbol, base_url=endpoint["base_url"], token=endpoint["token"]
        )

    async def get_spec(self, symbol: str) -> dict[str, Any] | None:
        # No account context in the signature — spec is instrument metadata
        # and identical across bridge instances for the same symbol.
        return await mt5_bridge.get_spec(symbol)

    async def get_position_deals(
        self, account_id: str, position_id: str
    ) -> list[dict[str, Any]]:
        endpoint = self._endpoint(account_id)
        return await mt5_bridge.get_position_deals(
            int(position_id),
            base_url=endpoint["base_url"], token=endpoint["token"],
        )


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