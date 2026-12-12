"""Platform-neutral contract for every execution broker adapter."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Mapping


class BrokerInterface(ABC):
    platform: str

    @abstractmethod
    async def connect(
        self, account_id: str, credentials: Mapping[str, str] | None = None
    ) -> dict[str, Any]:
        """Establish or verify a broker session for the account."""

    @abstractmethod
    async def disconnect(self, account_id: str) -> None:
        """Disconnect the broker session for the account."""

    @abstractmethod
    async def get_account_info(self, account_id: str) -> dict[str, Any] | None:
        """Return normalized balance, equity and account state."""

    @abstractmethod
    async def get_positions(self, account_id: str) -> list[dict[str, Any]]:
        """Return normalized open positions for the account."""

    @abstractmethod
    async def place_order(
        self,
        account_id: str,
        symbol: str,
        side: str,
        volume: float,
        sl: float | None = None,
        tp: float | None = None,
    ) -> dict[str, Any]:
        """Place a market order and return the normalized broker response."""

    @abstractmethod
    async def close_position(self, account_id: str, position_id: str) -> dict[str, Any]:
        """Close one position by its broker-specific identifier."""

    @abstractmethod
    async def get_historical_data(
        self, account_id: str, symbol: str, timeframe: str, limit: int
    ) -> list[dict[str, Any]]:
        """Return normalized historical bars for the account and instrument."""

    async def get_quote(self, account_id: str, symbol: str) -> dict[str, Any] | None:
        raise NotImplementedError(f"Quotes are not implemented for {self.platform}")

    async def get_spec(self, symbol: str) -> dict[str, Any] | None:
        raise NotImplementedError(f"Instrument specs are not implemented for {self.platform}")

    async def get_position_deals(
        self, account_id: str, position_id: str
    ) -> list[dict[str, Any]]:
        raise NotImplementedError(f"Position history is not implemented for {self.platform}")
