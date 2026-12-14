import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services" / "execution"))

from reconciliation.reconcile import closed_trade_metrics  # noqa: E402


def test_closed_trade_metrics_reconstructs_broker_exit():
    deals = [
        {
            "entry": "IN",
            "time": 1_797_000_000,
            "price": 3706.88,
            "profit": 0.0,
            "commission": 0.0,
            "swap": 0.0,
        },
        {
            "entry": "OUT",
            "time": 1_797_236_029,
            "price": 3693.41,
            "profit": 625.28,
            "commission": 0.0,
            "fee": 0.0,
            "swap": 0.0,
        },
    ]

    result = closed_trade_metrics(deals)

    assert result is not None
    assert result["entry_price"] == 3706.88
    assert result["exit_price"] == 3693.41
    assert result["profit_loss"] == 625.28
    assert result["commission"] == 0.0
    assert result["opened_at"] == datetime.fromtimestamp(1_797_000_000, tz=timezone.utc)
    assert result["closed_at"] == datetime.fromtimestamp(1_797_236_029, tz=timezone.utc)


def test_closed_trade_metrics_returns_none_without_exit_deal():
    assert closed_trade_metrics([{"entry": "IN", "time": 1_797_000_000}]) is None