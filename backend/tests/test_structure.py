"""Market structure tests (swings, BOS, CHOCH, sweeps, false breakouts)."""
import numpy as np
import pandas as pd

from hunter.indicators import compute_indicators
from hunter.structure import analyze_structure, find_swings, structure_bias


def _frame(closes, spread=0.4):
    rows = []
    for i, c in enumerate(closes):
        rows.append(
            {
                "ts": 1_700_000_000_000 + i * 3_600_000,
                "open": c - 0.1,
                "high": c + spread,
                "low": c - spread,
                "close": c,
                "volume": 1000.0,
            }
        )
    df = pd.DataFrame(rows)
    df.index = pd.to_datetime(df["ts"], unit="ms", utc=True)
    return compute_indicators(df)


def test_find_swings_on_known_pivots():
    df = _frame([100, 101, 105, 101, 100, 99, 103, 99, 100, 101, 102, 101, 100])
    highs, lows = find_swings(df, left=2, right=2)
    assert any(abs(price - 105.4) < 1e-6 for _, price in highs)
    assert any(abs(price - 98.6) < 1e-6 for _, price in lows)


def test_uptrend_detected():
    closes = list(np.linspace(100, 140, 60))
    # add oscillations so swings exist
    closes = [c + (2.0 if i % 10 < 5 else -2.0) for i, c in enumerate(closes)]
    df = _frame(closes)
    struct = analyze_structure(df)
    assert struct["available"] is True
    assert struct["trend"] in ("uptrend", "range")
    assert struct["support"] is not None
    assert struct["resistance"] is not None


def test_bos_bullish_after_clean_breakout():
    # flat base -> rally to peak -> pullback -> breakout above the peak
    closes = [100.0] * 30
    closes += list(np.linspace(100, 120, 16))[1:]
    closes += list(np.linspace(119, 110, 9))[1:]
    closes += [112.0, 116.0, 121.0, 123.0, 125.0]
    df = _frame(closes, spread=0.2)
    struct = analyze_structure(df)
    assert struct["available"]
    assert struct["last_swing_high"]["price"] > 110
    assert struct["bos"] == "bullish"
    bias, notes = structure_bias(struct)
    assert bias > 0
    assert any("break of structure" in n.lower() for n in notes)


def test_sweep_detected_on_wick_reclaim():
    rng = np.random.default_rng(3)
    closes = list(100.0 + rng.normal(0.0, 0.15, size=30))
    closes += list(np.linspace(100, 120, 16))[1:]
    closes += list(np.linspace(119, 108, 10))[1:]
    closes += list(108.0 + rng.normal(0.0, 0.1, size=4))
    df = _frame(closes, spread=0.3)
    # last bar: wick below the recent swing low then close back above it
    prev_low = float(df["low"].iloc[-16:-1].min())
    df.loc[df.index[-1], "low"] = prev_low - 1.5
    df.loc[df.index[-1], "close"] = prev_low + 0.5
    df.loc[df.index[-1], "open"] = prev_low + 0.2
    df.loc[df.index[-1], "high"] = prev_low + 1.0
    struct = analyze_structure(df)
    assert struct["sweep"] in ("bullish", "bearish")
    if struct["sweep"] == "bullish":
        assert struct["sweep_level"] is not None


def test_structure_bias_short_on_downtrend():
    closes = list(np.linspace(140, 100, 60))
    closes = [c + (-2.0 if i % 10 < 5 else 2.0) for i, c in enumerate(closes)]
    struct = analyze_structure(_frame(closes))
    bias, _ = structure_bias(struct)
    assert bias < 0


def test_short_history_is_unavailable():
    df = _frame([100.0] * 20)
    assert analyze_structure(df)["available"] is False
