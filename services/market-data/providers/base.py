"""Provider adapter interface.

Every market-data provider (MT5, external feeds) implements this contract
so the normalizer and collectors can treat them uniformly. Each candle/tick
must carry its source identity — prices from different providers are never
blindly averaged.
"""

from typing import Protocol


class MarketDataProvider(Protocol):
    name: str
    provider_type: str  # "mt5" | "external"

    async def connect(self) -> None: ...
    async def disconnect(self) -> None: ...
    async def get_candles(self, symbol: str, timeframe: str, count: int = 500): ...
    async def get_tick(self, symbol: str): ...
    async def health(self) -> dict: ...
