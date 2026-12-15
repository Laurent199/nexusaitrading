import uuid

import pytest
from pydantic import ValidationError

from app.api.v1.hosted_mt5 import _node_for_account, _node_list
from app.config import get_settings
from app.schemas.trading import AccountConnect


def hosted_payload(**overrides):
    data = {
        "platform": "mt5",
        "environment": "demo",
        "hosting_mode": "hosted",
        "credentials": {
            "account_number": "123456",
            "password": "secret",
            "server": "Broker-Demo",
        },
    }
    data.update(overrides)
    return data


def test_hosted_mt5_requires_complete_login_credentials():
    with pytest.raises(ValidationError, match="account_number, password and server"):
        AccountConnect(**hosted_payload(credentials={"account_number": "123456"}))


def test_hosted_mode_is_limited_to_mt5_family():
    with pytest.raises(ValidationError, match="only for MT5/FTMO"):
        AccountConnect(
            **hosted_payload(
                platform="ctrader",
                credentials={
                    "account_number": "123456",
                    "password": "secret",
                    "server": "server",
                },
            )
        )


def test_self_hosted_mt5_does_not_require_hosted_payload():
    account = AccountConnect(
        platform="mt5",
        hosting_mode="self-hosted",
        credentials={"account_number": "123456", "server": "Broker-Demo"},
    )
    assert account.hosting_mode == "self-hosted"


def test_hosted_node_assignment_is_deterministic(monkeypatch):
    monkeypatch.setenv("HOSTED_MT5_NODES", "eu-1,eu-2")
    get_settings.cache_clear()
    try:
        account_id = uuid.uuid4()
        assert _node_list() == ["eu-1", "eu-2"]
        assert _node_for_account(account_id) in {"eu-1", "eu-2"}
        assert _node_for_account(account_id) == _node_for_account(account_id)
    finally:
        get_settings.cache_clear()
