"""Indicator tests, including a causality (no look-ahead) check."""
import numpy as np
import pandas as pd

from conftest import make_candles
from hunter.indicators import (
    adx,
    atr,
    bollinger,
    compute_indicators,
    ema,
    macd,
    rsi,
    safe_float,
    vwap,
)


def test_ema_constant_series():
    s = pd.Series([5.0] * 50)
    assert np.allclose(ema(s, 10).to_numpy(), 5.0)


def test_rsi_extremes():
    up = pd.Series(np.arange(1, 80, dtype=float))
    down = pd.Series(np.arange(80, 1, -1, dtype=float))
    assert rsi(up, 14).iloc[-1] > 95
    assert rsi(down, 14).iloc[-1] < 5


def test_atr_positive():
    df = make_candles(100)
    a = atr(df, 14).dropna()
    assert len(a) > 50 and (a > 0).all()


def test_adx_bounds_and_columns():
    df = make_candles(200)
    out = adx(df, 14).dropna()
    assert {"adx", "plus_di", "minus_di"} <= set(out.columns)
    assert ((out["adx"] >= 0) & (out["adx"] <= 100)).all()
    assert ((out["plus_di"] >= 0) & (out["minus_di"] >= 0)).all()


def test_bollinger_order_and_squeeze_column():
    df = make_candles(200)
    bb = bollinger(df["close"]).dropna()
    assert (bb["upper"] >= bb["mid"]).all()
    assert (bb["mid"] >= bb["lower"]).all()
    assert bb["squeeze"].dtype == bool


def test_macd_hist_equals_line_minus_signal():
    df = make_candles(120)
    m = macd(df["close"])
    assert np.allclose(m["hist"].to_numpy(), (m["macd"] - m["signal"]).to_numpy())


def test_vwap_stays_within_day_range():
    df = make_candles(60)
    v = vwap(df).dropna()
    assert (v > 0).all()
    # VWAP must sit inside the min/max range for its UTC day
    for day, group in v.groupby(v.index.date):
        day_df = df[df.index.date == day]
        assert (group >= day_df["low"].min() - 1e-6).all()
        assert (group <= day_df["high"].max() + 1e-6).all()


def test_compute_indicators_adds_all_columns():
    df = make_candles(260)
    ind = compute_indicators(df)
    for col in ("ema_9", "ema_20", "ema_50", "ema_100", "ema_200", "rsi_14", "macd", "macd_signal",
                "macd_hist", "atr_14", "atr_pct", "adx_14", "bb_upper", "bb_lower", "bb_bandwidth",
                "bb_percent_b", "bb_squeeze", "vwap", "obv", "roc_5", "roc_10", "mom_accel",
                "vol_sma_20", "rvol", "vol_accel", "ema200_slope"):
        assert col in ind.columns, col
    assert len(ind) == len(df)


def test_indicators_are_causal_no_lookahead():
    """A value at bar i computed on the full series must equal the value computed on data up to bar i."""
    df = make_candles(200)
    full = compute_indicators(df)
    trunc = compute_indicators(df.iloc[:120].copy())
    for col in ("ema_9", "ema_50", "ema_200", "rsi_14", "macd_hist", "atr_14", "adx_14",
                "bb_upper", "vwap", "rvol", "vol_accel", "ema200_slope"):
        a = full[col].iloc[119]
        b = trunc[col].iloc[119]
        if pd.isna(a) and pd.isna(b):
            continue
        assert np.isclose(float(a), float(b), rtol=1e-9, atol=1e-9), col


def test_safe_float_handles_nan_and_inf():
    assert safe_float(float("nan")) is None
    assert safe_float(float("inf")) is None
    assert safe_float(1.23456789) == 1.234568
