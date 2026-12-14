import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

BRIDGE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE_DIR))

import bridge  # noqa: E402


@pytest.mark.asyncio
async def test_missing_position_with_exit_history_is_idempotent(monkeypatch):
    ticket = 12345
    exit_deal = SimpleNamespace(
        entry=bridge.mt5.DEAL_ENTRY_OUT,
        ticket=67890,
        time=1_700_000_000,
        price=1.25,
    )
    monkeypatch.setattr(bridge, "_require_mt5", lambda: None)
    monkeypatch.setattr(bridge.mt5, "positions_get", lambda **kwargs: None)
    monkeypatch.setattr(
        bridge.mt5,
        "history_deals_get",
        lambda **kwargs: [exit_deal],
    )
    monkeypatch.setattr(
        bridge.mt5,
        "order_send",
        lambda *_args, **_kwargs: pytest.fail("must not submit a second close order"),
    )

    result = await bridge.close_position(ticket)

    assert result["ok"] is True
    assert result["already_closed"] is True
    assert result["deal"] == exit_deal.ticket
    assert result["price"] == exit_deal.price


@pytest.mark.asyncio
async def test_missing_position_without_exit_history_still_returns_404(monkeypatch):
    monkeypatch.setattr(bridge, "_require_mt5", lambda: None)
    monkeypatch.setattr(bridge.mt5, "positions_get", lambda **kwargs: None)
    monkeypatch.setattr(bridge.mt5, "history_deals_get", lambda **kwargs: [])

    with pytest.raises(HTTPException) as exc_info:
        await bridge.close_position(12345)

    assert exc_info.value.status_code == 404