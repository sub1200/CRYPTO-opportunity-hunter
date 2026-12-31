"""Volume / liquidity evidence tests."""
import pandas as pd

from conftest import make_candles
from hunter.indicators import compute_indicators
from hunter.volume import (
    cvd_from_trades,
    liquidity_concentration,
    orderbook_imbalance,
    rvol,
    volume_profile,
    volume_stats,
)


def test_rvol_detects_spike():
    vol = pd.Series([100.0] * 50 + [300.0])
    value = rvol(vol)
    assert value is not None and 2.5 < value < 3.5


def test_rvol_not_enough_data():
    assert rvol(pd.Series([100.0] * 5)) is None


def test_volume_stats_marks_spike_on_last_bar():
    df = compute_indicators(make_candles(120, volatile_last=True))
    stats = volume_stats(df)
    assert stats["available"] is True
    assert stats["rvol"] is not None
    assert stats["spike"] is True
    assert stats["acceleration"] is not None
    assert "obv_slope_10" in stats


def test_orderbook_imbalance_sign_and_values():
    ob = {"bids": [[99.5, 10.0], [99.0, 20.0]], "asks": [[100.5, 5.0], [101.0, 5.0]]}
    res = orderbook_imbalance(ob)
    assert res["available"] is True
    assert -1.0 <= res["imbalance"] <= 1.0
    assert res["imbalance"] > 0.3
    assert res["concentration_top10"] is not None


def test_orderbook_missing_is_unavailable():
    res = orderbook_imbalance(None)
    assert res["available"] is False


def test_liquidity_concentration_requires_book():
    assert liquidity_concentration({"bids": [], "asks": []}) is None


def test_cvd_requires_reliable_side_data():
    assert cvd_from_trades(None)["available"] is False
    assert cvd_from_trades([{"side": "buy", "amount": 1.0}] * 5)["available"] is False
    trades = [{"side": "buy", "amount": 2.0}] * 8 + [{"side": "sell", "amount": 1.0}] * 4
    res = cvd_from_trades(trades)
    assert res["available"] is True
    assert res["delta"] == 12.0
    assert 0.3 < res["delta_ratio"] <= 1.0


def test_volume_profile_ordering():
    df = compute_indicators(make_candles(200))
    vp = volume_profile(df)
    assert vp["available"] is True
    assert vp["value_area_low"] <= vp["poc"] <= vp["value_area_high"]
    assert vp["poc"] is not None


def test_volume_profile_unavailable_on_short_history():
    assert volume_profile(make_candles(10))["available"] is False
