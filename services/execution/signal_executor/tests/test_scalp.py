import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services" / "execution"))

from signal_executor import executor  # noqa: E402


def test_forex_majors_pip_brackets_buy():
    sl, tp = executor.scalp_brackets("BUY", 1.10000, "forex", "EUR/USD")
    assert abs((tp - 1.10000) - 10 * 0.0001) < 1e-9
    assert abs((1.10000 - sl) - 10 * 0.0001) < 1e-9
    assert sl < 1.10000 < tp


def test_forex_majors_pip_brackets_sell():
    sl, tp = executor.scalp_brackets("SELL", 1.10000, "forex", "EUR/USD")
    assert tp < 1.10000 < sl
    assert abs((sl - 1.10000) - 10 * 0.0001) < 1e-9


def test_jpy_pairs_use_larger_pip():
    sl, tp = executor.scalp_brackets("BUY", 150.000, "forex", "USD/JPY")
    # 10 pips at 0.01 pip size = 0.10 yen
    assert abs((tp - 150.000) - 0.10) < 1e-9
    assert abs((150.000 - sl) - 0.10) < 1e-9


def test_metals_use_percentage():
    sl, tp = executor.scalp_brackets("BUY", 2600.0, "metal", "XAU/USD")
    # default 0.1% of 2600 = 2.6
    assert abs((tp - 2600.0) - 2.6) < 1e-6
    assert abs((2600.0 - sl) - 2.6) < 1e-6


def test_crypto_use_percentage():
    sl, tp = executor.scalp_brackets("SELL", 100000.0, "crypto", "BTC/USD")
    assert abs((sl - 100000.0) - 100.0) < 1e-6  # 0.1% above for a sell stop
    assert abs((100000.0 - tp) - 100.0) < 1e-6


def test_unknown_category_falls_back_to_percentage():
    sl, tp = executor.scalp_brackets("BUY", 5000.0, "indices", "US30")
    assert abs((tp - 5000.0) - 5.0) < 1e-6


def test_distances_respect_env_overrides(monkeypatch):
    monkeypatch.setattr(executor, "SCALP_TP_PIPS", 5.0)
    monkeypatch.setattr(executor, "SCALP_SL_PIPS", 15.0)
    sl, tp = executor.scalp_brackets("BUY", 1.10000, "forex", "EUR/USD")
    assert abs((tp - 1.10000) - 5 * 0.0001) < 1e-9
    assert abs((1.10000 - sl) - 15 * 0.0001) < 1e-9
