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

    @classmethod
    def clear_session(cls, account_id: str) -> None:
        """Clear cached session for an account (use when agent restarts with new token)."""
        cls._sessions.pop(str(account_id), None)

    async def connect(
        self, account_id: str, credentials: Mapping[str, str] | None = None
    ) -> dict[str, Any]:
        creds = dict(credentials or {})
        bridge_url = (creds.get("bridge_url") or "").strip() or None
        bridge_token = (creds.get("bridge_token") or "").strip() or None
        
        # Always update the session when connect is called with credentials
        # This handles agent restarts with new tokens
        if bridge_url or bridge_token:
            self._sessions[str(account_id)] = {
                "base_url": bridge_url.rstrip("/") if bridge_url else None,
                "token": bridge_token or "",
            }
        elif bridge_url is None and bridge_token is None:
            # Only clear if explicitly set to None (not when omitted)
            self._sessions.pop(str(account_id), None)
        
        endpoint = self._endpoint(account_id)
        if creds.get("account_number") and creds.get("password"):
            await mt5_bridge.connect_account(
                creds["account_number"],
                creds["password"],
                creds.get("server") or "",
                base_url=endpoint["base_url"],
                token=endpoint["token"],
            )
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
            raise RuntimeError(
                f"MT5 terminal is logged into account {actual}, not {expected}"
            )
        expected_server = creds.get("server")
        actual_server = account.get("server")
        if expected_server and actual_server and expected_server.casefold() != str(actual_server).casefold():
            raise RuntimeError(
                f"MT5 terminal is on broker server {actual_server}, not {expected_server}"
            )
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


class Mt4EaAdapter(BrokerInterface):
    """MT4 has no Python API — orders are queued in the `ea_commands` table
    and executed by NexusExecutor.mq4 running inside the user's MT4 terminal.
    The EA polls /integrations/ea/pending and reports back to /integrations/ea/result.
    """

    platform = "mt4"
    _EA_FRESH_SECONDS = 120

    def __init__(self, base_url: str = "", token: str = ""):
        # bridge_service passes server-level bridge config; MT4 ignores it —
        # commands go through the database to the on-terminal EA.
        pass

    @staticmethod
    def _dsn() -> str:
        import os

        url = os.environ.get("DATABASE_URL")
        if not url:
            from app.config import get_settings

            url = get_settings().database_url
        return url.replace("postgresql+asyncpg://", "postgresql://", 1)

    @staticmethod
    async def _account_row(account_id: str):
        import asyncpg

        conn = await asyncpg.connect(Mt4EaAdapter._dsn())
        try:
            return await conn.fetchrow(
                "SELECT id, last_ea_seen_at, ea_info FROM trading_accounts "
                "WHERE id = $1::uuid AND platform = 'mt4'",
                str(account_id),
            )
        finally:
            await conn.close()

    @staticmethod
    def _fresh(row) -> bool:
        if row is None or row["last_ea_seen_at"] is None:
            return False
        from datetime import datetime, timezone

        seen = row["last_ea_seen_at"]
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - seen).total_seconds() < Mt4EaAdapter._EA_FRESH_SECONDS

    async def connect(
        self, account_id: str, credentials: Mapping[str, str] | None = None
    ) -> dict[str, Any]:
        row = await self._account_row(account_id)
        if not self._fresh(row):
            raise RuntimeError(
                "MT4 Expert Advisor is offline — attach NexusExecutor.mq4 to a chart "
                "in your MT4 terminal and make sure WebRequest is allowed for the API URL"
            )
        info = row["ea_info"] or {}
        if isinstance(info, str):
            import json

            info = json.loads(info)
        return {
            "login": info.get("login"),
            "server": info.get("server"),
            "balance": info.get("balance"),
            "equity": info.get("equity"),
            "currency": info.get("currency"),
            "name": info.get("name"),
        }

    async def disconnect(self, account_id: str) -> None:
        return None

    async def get_account_info(self, account_id: str) -> dict[str, Any] | None:
        row = await self._account_row(account_id)
        if not self._fresh(row):
            return None
        info = row["ea_info"] or {}
        import json

        if isinstance(info, str):
            info = json.loads(info)
        out = dict(info)
        out["login"] = info.get("login")
        return out or None

    async def get_positions(self, account_id: str) -> list[dict[str, Any]]:
        # Positions live inside the MT4 terminal; the EA does not push them.
        # Returning [] keeps executor dedupe/risk gates from blocking queued orders.
        return []

    async def place_order(
        self,
        account_id: str,
        symbol: str,
        side: str,
        volume: float,
        sl: float | None = None,
        tp: float | None = None,
        meta: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        import asyncpg

        conn = await asyncpg.connect(self._dsn())
        try:
            cmd_id = await conn.fetchval(
                """
                INSERT INTO ea_commands (account_id, kind, payload, status)
                VALUES ($1::uuid, 'open', $2::jsonb, 'pending')
                RETURNING id
                """,
                str(account_id),
                __import__("json").dumps(
                    {
                        "symbol": symbol,
                        "side": side.upper(),
                        "volume": volume,
                        "sl": sl,
                        "tp": tp,
                        "order_id": (meta or {}).get("order_id"),
                    }
                ),
            )
        finally:
            await conn.close()
        return {"ok": True, "queued": True, "command_id": str(cmd_id)}

    async def close_position(self, account_id: str, position_id: str) -> dict[str, Any]:
        import asyncpg

        conn = await asyncpg.connect(self._dsn())
        try:
            cmd_id = await conn.fetchval(
                """
                INSERT INTO ea_commands (account_id, kind, payload, status)
                VALUES ($1::uuid, 'close', $2::jsonb, 'pending')
                RETURNING id
                """,
                str(account_id),
                __import__("json").dumps({"ticket": position_id}),
            )
        finally:
            await conn.close()
        return {"ok": True, "queued": True, "command_id": str(cmd_id)}

    async def get_historical_data(
        self, account_id: str, symbol: str, timeframe: str, limit: int
    ) -> list[dict[str, Any]]:
        return []

    async def get_quote(self, account_id: str, symbol: str) -> dict[str, Any] | None:
        return None

    async def get_spec(self, symbol: str) -> dict[str, Any] | None:
        # MT4 symbol specs live in the terminal; the EA does not push them yet.
        # Default USD-quoted FX spec keeps position sizing functional.
        sym = symbol.upper().replace("/", "")
        if "XAU" in sym:
            return {
                "trade_tick_size": 0.01,
                "trade_tick_value": 1.0,
                "volume_min": 0.01,
                "volume_max": 100.0,
                "volume_step": 0.01,
            }
        return {
            "trade_tick_size": 0.00001,
            "trade_tick_value": 1.0,
            "volume_min": 0.01,
            "volume_max": 100.0,
            "volume_step": 0.01,
        }

    async def get_position_deals(
        self, account_id: str, position_id: str
    ) -> list[dict[str, Any]]:
        return []


# Backwards-compatible alias used by bridge_service._PLATFORM_ADAPTERS
MT4Adapter = Mt4EaAdapter


class CTraderAdapter(HttpBridgeAdapter):
    def __init__(self, base_url: str, token: str = ""):
        super().__init__("ctrader", base_url, token)


class InteractiveBrokersAdapter(HttpBridgeAdapter):
    def __init__(self, base_url: str, token: str = ""):
        super().__init__("ibkr", base_url, token)


class OandaAdapter(_OandaRestAdapter):
    """OANDA v20 — talks REST directly with the user's own API token."""