import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services" / "execution"))

from signal_executor import executor  # noqa: E402
from execution.signal_executor import news  # noqa: E402


class _Adapter:
    def __init__(self, spec):
        self.spec = spec

    async def get_spec(self, symbol):
        return self.spec


EURUSD_SPEC = {
    "trade_tick_size": 0.00001,
    "trade_tick_value": 1.0,
    "volume_min": 0.01,
    "volume_max": 100.0,
    "volume_step": 0.01,
}


def _size(equity, risk, max_risk=None, sl=1.0985):
    return asyncio.run(
        executor.position_size(
            _Adapter(EURUSD_SPEC), "EUR/USD", 1.1000, sl, risk, equity, max_risk_percent=max_risk
        )
    )


def test_wilson_lower_penalises_small_samples():
    assert executor.wilson_lower(0, 0.9) == 0.0
    assert executor.wilson_lower(5, 0.8) < executor.wilson_lower(500, 0.8) < 0.8


def test_scaled_risk_stays_at_floor_without_proven_edge(monkeypatch):
    monkeypatch.setattr(executor, "RISK_FLOOR", 0.25)
    monkeypatch.setattr(executor, "RISK_FULL_EDGE", 0.10)

    assert executor.scaled_risk_percent(1.0, (200, 0.50), (200, 0.70)) == pytest.approx(0.25)
    assert executor.scaled_risk_percent(1.0, (5, 0.80), (0, 0.0)) == pytest.approx(0.25)


def test_scaled_risk_grows_with_measured_accuracy_and_caps_at_max(monkeypatch):
    monkeypatch.setattr(executor, "RISK_FLOOR", 0.25)
    monkeypatch.setattr(executor, "RISK_FULL_EDGE", 0.10)

    modest = executor.scaled_risk_percent(1.0, (300, 0.57), (300, 0.57))
    strong = executor.scaled_risk_percent(1.0, (2000, 0.70), (2000, 0.70))

    assert 0.25 < modest < strong
    assert strong == pytest.approx(1.0)


def test_live_accounts_are_capped(monkeypatch):
    monkeypatch.setattr(executor, "LIVE_MAX_RISK_PERCENT", 0.5)

    assert executor.effective_max_risk(10.0, "live") == 0.5
    assert executor.effective_max_risk(0.25, "live") == 0.25
    assert executor.effective_max_risk(10.0, "demo") == 10.0


def test_position_size_matches_risk(monkeypatch):
    monkeypatch.setattr(executor, "MAX_VOLUME", 0.5)
    # 15 pips = 1500 ticks = $150 per lot; 0.5% of 10,000 = $50 -> 0.33 lots
    assert _size(10_000, 0.5) == pytest.approx(0.33)


def test_position_size_skips_when_minimum_lot_exceeds_risk_cap(monkeypatch):
    monkeypatch.setattr(executor, "MAX_VOLUME", 0.5)
    # Minimum lot risks $1.50; 0.5% of $100 is $0.50.
    assert _size(100, 0.125, max_risk=0.5) is None


def test_position_size_uses_minimum_lot_within_risk_cap(monkeypatch):
    monkeypatch.setattr(executor, "MAX_VOLUME", 0.5)
    # Scaled risk $0.625 is under one minimum lot ($1.50), cap $2.50 allows it.
    assert _size(500, 0.125, max_risk=0.5) == pytest.approx(0.01)


@pytest.mark.parametrize(
    ("direction", "stop", "target", "quote", "entry", "reason"),
    [
        ("BUY", 1.0985, 1.1030, {"bid": 1.1000, "ask": 1.1001}, 1.1001, None),
        ("SELL", 1.1015, 1.0970, {"bid": 1.1000, "ask": 1.1001}, 1.1000, None),
        ("BUY", 1.0985, 1.1030, {"bid": 1.0980, "ask": 1.0981}, None, "outside"),
        ("BUY", 1.0985, 1.1030, {"bid": 1.1000, "ask": 1.1010}, None, "spread"),
        ("BUY", 1.0985, 1.1030, None, None, None),
    ],
)
def test_live_entry_gate(monkeypatch, direction, stop, target, quote, entry, reason):
    monkeypatch.setattr(executor, "MAX_SPREAD_SL_RATIO", 0.15)

    got_entry, got_reason = executor.live_entry_gate(direction, stop, target, quote)

    assert got_entry == entry
    assert (got_reason is None) if reason is None else (reason in got_reason)


def test_news_parse_keeps_only_configured_impacts():
    raw = [
        {"title": "CPI m/m", "country": "USD", "date": "2026-12-16T08:30:00-05:00", "impact": "High"},
        {"title": "Speech", "country": "USD", "date": "2026-12-16T09:00:00-05:00", "impact": "Low"},
        {"title": "Broken", "country": "EUR", "date": "not a date", "impact": "High"},
    ]

    events = news.parse_events(raw, {"high"})

    assert [e["title"] for e in events] == ["CPI m/m"]
    assert events[0]["time"] == datetime(2026, 12, 16, 13, 30, tzinfo=timezone.utc)


def test_news_blackout_matches_either_currency_inside_window():
    at = datetime(2026, 12, 16, 13, 30, tzinfo=timezone.utc)
    events = [{"currency": "USD", "time": at, "title": "CPI m/m"}]

    assert news.blackout_event("EUR/USD", at - timedelta(minutes=29), events, 30, 30)
    assert news.blackout_event("USDJPY", at + timedelta(minutes=30), events, 30, 30)
    assert news.blackout_event("EUR/USD", at - timedelta(minutes=31), events, 30, 30) is None
    assert news.blackout_event("EUR/GBP", at, events, 30, 30) is None


def test_login_mismatch_blocks_trading_on_the_wrong_account():
    account = {"account_reference": "117118729"}

    assert "not 117118729" in executor.login_mismatch(account, {"login": 55501234})
    assert executor.login_mismatch(account, {"login": 117118729}) is None
    assert executor.login_mismatch({"account_reference": None}, {"login": 1}) is None
