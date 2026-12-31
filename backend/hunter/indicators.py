"""Technical indicators. Every calculation is causal (uses only past/current data),
so the same functions are safe to use inside the backtester without look-ahead.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False).mean()


def sma(series: pd.Series, length: int) -> pd.Series:
    return series.rolling(length, min_periods=1).mean()


def rsi(close: pd.Series, length: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()
    avg_loss = loss.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100.0 - (100.0 / (1.0 + rs))
    # when avg_loss == 0 and avg_gain > 0 -> RSI 100; both zero -> 50
    out = out.where(avg_loss != 0.0, np.where(avg_gain > 0, 100.0, 50.0))
    return out


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False).mean()
    hist = line - sig
    return pd.DataFrame({"macd": line, "signal": sig, "hist": hist})


def true_range(df: pd.DataFrame) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    prev_close = close.shift(1)
    tr = pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1)
    return tr


def atr(df: pd.DataFrame, length: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()


def adx(df: pd.DataFrame, length: int = 14) -> pd.DataFrame:
    up = df["high"].diff()
    down = -df["low"].diff()
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    tr = true_range(df)
    atr_w = tr.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()
    plus_di = 100.0 * pd.Series(plus_dm, index=df.index).ewm(alpha=1.0 / length, adjust=False).mean() / atr_w
    minus_di = 100.0 * pd.Series(minus_dm, index=df.index).ewm(alpha=1.0 / length, adjust=False).mean() / atr_w
    denom = (plus_di + minus_di).replace(0.0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / denom
    adx_line = dx.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()
    return pd.DataFrame({"adx": adx_line, "plus_di": plus_di, "minus_di": minus_di})


def bollinger(close: pd.Series, length: int = 20, mult: float = 2.0) -> pd.DataFrame:
    mid = close.rolling(length, min_periods=length).mean()
    std = close.rolling(length, min_periods=length).std(ddof=0)
    upper = mid + mult * std
    lower = mid - mult * std
    width = (upper - lower) / mid.replace(0.0, np.nan)
    # percent_b: 0 at lower band, 1 at upper band
    pct_b = (close - lower) / (upper - lower).replace(0.0, np.nan)
    # squeeze: current bandwidth in the lowest 25% of the last 100 bars
    bw_rank = width.rolling(100, min_periods=20).apply(
        lambda x: float((x[:-1] <= x[-1]).mean()) if len(x) > 1 else np.nan, raw=True
    )
    squeeze = bw_rank <= 0.25
    return pd.DataFrame(
        {"upper": upper, "mid": mid, "lower": lower, "bandwidth": width, "percent_b": pct_b, "squeeze": squeeze}
    )


def vwap(df: pd.DataFrame) -> pd.Series:
    """Session VWAP anchored to each UTC day (requires a DatetimeIndex)."""
    if not isinstance(df.index, pd.DatetimeIndex) or len(df) == 0:
        typical = (df["high"] + df["low"] + df["close"]) / 3.0
        vol = df["volume"]
        return (typical * vol).cumsum() / vol.cumsum().replace(0.0, np.nan)
    typical = (df["high"] + df["low"] + df["close"]) / 3.0
    vol = df["volume"].astype(float)
    day = df.index.tz_convert("UTC").date if df.index.tz is not None else df.index.date
    pv = (typical * vol).groupby(day).cumsum()
    vv = vol.groupby(day).cumsum().replace(0.0, np.nan)
    return pv / vv


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    direction = np.sign(close.diff().fillna(0.0))
    return (direction * volume).cumsum()


def roc(series: pd.Series, n: int = 10) -> pd.Series:
    return (series / series.shift(n) - 1.0) * 100.0


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of `df` with every indicator column the engine needs."""
    out = df.copy()
    close = out["close"].astype(float)
    vol = out["volume"].astype(float)

    for length in (9, 20, 50, 100, 200):
        out[f"ema_{length}"] = ema(close, length)
    out["rsi_14"] = rsi(close, 14)
    m = macd(close)
    out["macd"] = m["macd"]
    out["macd_signal"] = m["signal"]
    out["macd_hist"] = m["hist"]
    out["atr_14"] = atr(out, 14)
    out["atr_pct"] = out["atr_14"] / close.replace(0.0, np.nan) * 100.0
    a = adx(out, 14)
    out["adx_14"] = a["adx"]
    out["plus_di"] = a["plus_di"]
    out["minus_di"] = a["minus_di"]
    bb = bollinger(close)
    for col in ("upper", "mid", "lower", "bandwidth", "percent_b", "squeeze"):
        out[f"bb_{col}"] = bb[col]
    out["vwap"] = vwap(out)
    out["obv"] = obv(close, vol)
    out["roc_5"] = roc(close, 5)
    out["roc_10"] = roc(close, 10)
    out["mom_accel"] = out["roc_5"].diff(3)
    out["vol_sma_20"] = vol.rolling(20, min_periods=5).mean()
    out["vol_sma_5"] = vol.rolling(5, min_periods=2).mean()
    out["rvol"] = vol / vol.shift(1).rolling(20, min_periods=10).mean().replace(0.0, np.nan)
    out["vol_accel"] = out["vol_sma_5"] / out["vol_sma_20"].replace(0.0, np.nan)
    out["ema200_slope"] = (out["ema_200"] / out["ema_200"].shift(10) - 1.0) * 100.0
    return out


def safe_float(value, digits: int | None = 6) -> float | None:
    """Convert numpy/pandas scalars to JSON-safe floats; NaN/Inf -> None."""
    try:
        if value is None:
            return None
        f = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(f):
        return None
    return round(f, digits) if digits is not None else f
