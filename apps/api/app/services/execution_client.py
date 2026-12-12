"""API-side bridge to the execution gateway service.

Bootstraps services/ onto sys.path so the API can call the gateway
without the services tree being an installed package.
"""

from __future__ import annotations

import sys
from pathlib import Path

_SERVICES = Path(__file__).resolve().parents[4] / "services"
if str(_SERVICES) not in sys.path:
    sys.path.insert(0, str(_SERVICES))

from execution.adapters import mt5_bridge  # noqa: E402
from execution.bridge_service import BrokerNotConfigured, bridge_service, normalize_platform  # noqa: E402
from execution.gateway.gateway import dispatch_close, dispatch_market_order  # noqa: E402

__all__ = [
    "dispatch_market_order",
    "dispatch_close",
    "bridge_service",
    "BrokerNotConfigured",
    "normalize_platform",
    "mt5_bridge",
]
