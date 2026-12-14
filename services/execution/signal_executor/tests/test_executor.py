import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services" / "execution"))

from signal_executor import executor  # noqa: E402


def _prediction(direction, probability_up, probability_down, entry=1.0, stop=0.99, target=1.02):
    return {
        "direction": direction,
        "probability_up": probability_up,
        "probability_down": probability_down,
        "entry_reference": entry,
        "stop_loss": stop,
        "take_profit": target,
    }


def test_directional_probability_uses_probability_for_side():
    buy = _prediction("BUY", 0.82, 0.18)
    sell = _prediction("SELL", 0.17, 0.83, stop=1.01, target=0.98)

    assert executor.directional_probability(buy) == 0.82
    assert executor.directional_probability(sell) == 0.83


def test_rank_predictions_filters_below_threshold_and_sorts(monkeypatch):
    monkeypatch.setattr(executor, "MIN_CONFIDENCE", 0.75)
    monkeypatch.setattr(executor, "MAX_CONFIDENCE", 1.0)
    low = _prediction("BUY", 0.74, 0.26)
    lower = _prediction("SELL", 0.20, 0.80, stop=1.01, target=0.98)
    top = _prediction("BUY", 0.91, 0.09)

    ranked = executor.rank_predictions([low, lower, top])

    assert ranked == [top, lower]


@pytest.mark.parametrize(
    ("direction", "stop", "target", "expected"),
    [
        ("BUY", 0.99, 1.02, True),
        ("BUY", 1.01, 1.02, False),
        ("SELL", 1.01, 0.98, True),
        ("SELL", 0.99, 0.98, False),
        ("WAIT", 0.99, 1.02, False),
    ],
)
def test_valid_bracket(direction, stop, target, expected):
    prediction = _prediction(direction, 0.9, 0.1, stop=stop, target=target)

    assert executor.valid_bracket(prediction) is expected


@pytest.mark.parametrize(
    ("account_info", "expected"),
    [
        (None, "broker account data unavailable"),
        ({"equity": 0, "trade_allowed": True}, "broker equity unavailable"),
        (
            {"equity": 1000, "trade_allowed": False},
            "MT5 account trading not allowed",
        ),
        (
            {"equity": 1000, "trade_allowed": True, "terminal_trade_allowed": False},
            "MT5 terminal Algo Trading disabled or unavailable",
        ),
        (
            {
                "equity": 1000,
                "trade_allowed": True,
                "terminal_trade_allowed": True,
                "terminal_tradeapi_disabled": True,
            },
            "MT5 terminal API trading disabled",
        ),
        (
            {
                "equity": 1000,
                "trade_allowed": True,
                "terminal_trade_allowed": True,
                "terminal_tradeapi_disabled": False,
            },
            None,
        ),
    ],
)
def test_mt5_account_gate_fails_closed(account_info, expected):
    assert executor.account_trading_gate("mt5", account_info) == expected


def test_adverse_signal_requires_new_opposite_direction(monkeypatch):
    monkeypatch.setattr(executor, "ADVERSE_EXIT_CONFIDENCE", 0.8)
    opened_at = datetime.now(timezone.utc)
    position = {"symbol": "EURUSD", "type": "BUY"}
    stale = _prediction("SELL", 0.1, 0.9, stop=1.01, target=0.98)
    stale.update(symbol="EUR/USD", generated_at=opened_at - timedelta(seconds=1))
    same_direction = _prediction("BUY", 0.9, 0.1)
    same_direction.update(symbol="EURUSD", generated_at=opened_at + timedelta(seconds=1))
    reversal = _prediction("SELL", 0.1, 0.85, stop=1.01, target=0.98)
    reversal.update(symbol="EUR/USD", generated_at=opened_at + timedelta(seconds=2))

    assert executor.adverse_signal_for_position(
        position, opened_at, [stale, same_direction, reversal]
    ) is reversal


def test_adverse_signal_below_threshold_does_not_close(monkeypatch):
    monkeypatch.setattr(executor, "ADVERSE_EXIT_CONFIDENCE", 0.8)
    opened_at = datetime.now(timezone.utc)
    position = {"symbol": "EURUSD", "type": "BUY"}
    weak_reversal = _prediction("SELL", 0.2, 0.79, stop=1.01, target=0.98)
    weak_reversal.update(symbol="EURUSD", generated_at=opened_at + timedelta(seconds=1))

    assert executor.adverse_signal_for_position(position, opened_at, [weak_reversal]) is None