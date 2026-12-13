"""Selects a broker adapter without exposing platform details to trading code."""

from __future__ import annotations

import sys
from pathlib import Path

_API = Path(__file__).resolve().parents[2] / "apps" / "api"
if str(_API) not in sys.path:
    sys.path.insert(0, str(_API))

from app.config import Settings, get_settings  # noqa: E402
from execution.adapters.broker import BrokerInterface  # noqa: E402
from execution.adapters.platforms import (  # noqa: E402
    CTraderAdapter,
    InteractiveBrokersAdapter,
    MT4Adapter,
    MT5Adapter,
    OandaAdapter,
)


class BrokerNotConfigured(RuntimeError):
    pass


_PLATFORM_ADAPTERS = {
    "mt4": MT4Adapter,
    "ctrader": CTraderAdapter,
    "ibkr": InteractiveBrokersAdapter,
    "oanda": OandaAdapter,
}


def normalize_platform(platform: str) -> str:
    normalized = (
        platform.strip().lower().replace(" ", "").replace("-", "").replace("_", "")
    )
    aliases = {
        "metatrader4": "mt4",
        "metatrader5": "mt5",
        "ctrader": "ctrader",
        "interactivebrokers": "ibkr",
        "oanda": "oanda",
        "ftmo": "mt5",
    }
    return aliases.get(normalized, normalized)


class BridgeService:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    def for_platform(self, platform: str) -> BrokerInterface:
        normalized = normalize_platform(platform)
        if normalized == "ftmo":
            normalized = "mt5"
        if normalized == "mt5":
            return MT5Adapter()
        if normalized == "oanda":
            # OANDA talks REST directly with per-account API tokens — no
            # server-side bridge URL required.
            return OandaAdapter()
        adapter_type = _PLATFORM_ADAPTERS.get(normalized)
        if adapter_type is None:
            raise BrokerNotConfigured(f"Unsupported broker platform: {platform}")
        config = self.settings.broker_bridge_map.get(normalized)
        # Bridge URL may also come from per-account credentials (bridge_url /
        # bridge_token supplied at connect time), so a missing server-level
        # config is not fatal — the adapter raises a clear error only if a
        # call is made with neither configured.
        return adapter_type(config.get("url", "") if config else "", config.get("token", "") if config else "")


bridge_service = BridgeService()