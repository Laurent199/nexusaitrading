import json
from inspect import isabstract
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

SERVICES = Path(__file__).resolve().parents[3] / "services"
if str(SERVICES) not in sys.path:
    sys.path.insert(0, str(SERVICES))

from app.config import Settings, get_settings
from app.security.broker_credentials import decrypt_credentials, encrypt_credentials
from execution.adapters.broker import BrokerInterface
from execution.adapters.http_bridge import HttpBridgeAdapter
from execution.adapters.platforms import (
    CTraderAdapter,
    InteractiveBrokersAdapter,
    MT4Adapter,
    MT5Adapter,
    OandaAdapter,
)
from execution.bridge_service import BrokerNotConfigured, BridgeService, normalize_platform


def test_platform_aliases_normalize():
    assert normalize_platform("MetaTrader 4") == "mt4"
    assert normalize_platform("MT5") == "mt5"
    assert normalize_platform("cTrader") == "ctrader"
    assert normalize_platform("Interactive Brokers") == "ibkr"
    assert normalize_platform("OANDA") == "oanda"


def test_registered_adapters_implement_contract():
    assert not isabstract(MT5Adapter)
    assert not isabstract(MT4Adapter)
    assert not isabstract(CTraderAdapter)
    assert not isabstract(InteractiveBrokersAdapter)
    assert not isabstract(OandaAdapter)
    assert issubclass(HttpBridgeAdapter, BrokerInterface)


def test_bridge_service_selects_mt5_and_configured_external_bridge():
    settings = Settings(
        broker_bridges=json.dumps({"ctrader": {"url": "https://bridge.example", "token": "test"}})
    )
    service = BridgeService(settings)
    assert isinstance(service.for_platform("MetaTrader 5"), MT5Adapter)
    adapter = service.for_platform("cTrader")
    assert isinstance(adapter, CTraderAdapter)
    assert adapter.base_url == "https://bridge.example"
    assert adapter.token == "test"


def test_bridge_service_rejects_unconfigured_platforms():
    service = BridgeService(Settings(broker_bridges="{}"))
    # OANDA needs no server config — it uses per-account API tokens.
    assert isinstance(service.for_platform("oanda"), OandaAdapter)
    # Bridge platforms without server config still return an adapter; the
    # endpoint can come from per-account bridge_url credentials at connect().
    ctrader = service.for_platform("ctrader")
    assert isinstance(ctrader, CTraderAdapter)
    assert ctrader.base_url == ""
    with pytest.raises(BrokerNotConfigured, match="Unsupported"):
        service.for_platform("unsupported")


def test_broker_credentials_are_encrypted(monkeypatch):
    monkeypatch.setenv("BROKER_CREDENTIALS_ENCRYPTION_KEY", Fernet.generate_key().decode())
    get_settings.cache_clear()
    credentials = {"account_id": "account-123", "access_token": "private-token"}
    encrypted = encrypt_credentials(credentials)
    assert encrypted is not None
    assert "private-token" not in encrypted
    assert decrypt_credentials(encrypted) == credentials
    get_settings.cache_clear()
