"""Market structure analysis: swings, BOS, CHOCH, sweeps, S/R, false breakouts.

All functions are deterministic and only read the candles given to them
(pass closed candles only when the caller wants "as of now" semantics).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .indicators import safe_float


def find_swings(df: pd.DataFrame, left: int = 2, right: int = 2) -> Tuple[List[Tuple[int, float]], List[Tuple[int, float]]]:
    """Pivot highs/lows. A pivot needs `left` lower bars before and `right` lower bars after."""
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    n = len(df)
    swing_highs: List[Tuple[int, float]] = []
    swing_lows: List[Tuple[int, float]] = []
    for i in range(left, n - right):
        hw = highs[i - left:i + right + 1]
        if highs[i] == hw.max() and int(np.argmax(hw)) == left:
            swing_highs.append((i, float(highs[i])))
        lw = lows[i - left:i + right + 1]
        if lows[i] == lw.min() and int(np.argmin(lw)) == left:
            swing_lows.append((i, float(lows[i])))
    return swing_highs, swing_lows


def _nearest_above(levels: List[float], price: float) -> Optional[float]:
    above = [lv for lv in levels if lv > price]
    return min(above) if above else None


def _nearest_below(levels: List[float], price: float) -> Optional[float]:
    below = [lv for lv in levels if lv < price]
    return max(below) if below else None


def analyze_structure(df: pd.DataFrame, swing_lookback: int = 3) -> Dict[str, Any]:
    n = len(df)
    if n < 40:
        return {"available": False, "unavailable": ["insufficient_history"], "bars": n}

    close = df["close"].to_numpy(dtype=float)
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    price = float(close[-1])

    swing_highs, swing_lows = find_swings(df, swing_lookback, swing_lookback)
    if len(swing_highs) < 2 or len(swing_lows) < 2:
        swing_highs, swing_lows = find_swings(df, 2, 2)
    if not swing_highs or not swing_lows:
        return {"available": False, "unavailable": ["no_swings"], "bars": n}

    highs = [p for _, p in swing_highs]
    lows = [p for _, p in swing_lows]
    hh = sum(1 for a, b in zip(highs, highs[1:]) if b > a)
    lh = sum(1 for a, b in zip(highs, highs[1:]) if b < a)
    hl = sum(1 for a, b in zip(lows, lows[1:]) if b > a)
    ll = sum(1 for a, b in zip(lows, lows[1:]) if b < a)

    if len(highs) >= 2 and len(lows) >= 2:
        if highs[-1] > highs[-2] and lows[-1] > lows[-2]:
            trend = "uptrend"
        elif highs[-1] < highs[-2] and lows[-1] < lows[-2]:
            trend = "downtrend"
        else:
            trend = "range"
    else:
        trend = "range"

    # Prefer a fresh swing (last ~45 bars); otherwise fall back to the 20-bar extreme
    # so BOS / sweep checks stay meaningful on noisy data.
    recent_sw_highs = [s for s in swing_highs if s[0] >= n - 25]
    recent_sw_lows = [s for s in swing_lows if s[0] >= n - 25]
    if recent_sw_highs:
        sh_idx, sh_price = recent_sw_highs[-1]
    else:
        seg = high[n - 23:n - 3]
        sh_idx = int(n - 23 + int(np.argmax(seg)))
        sh_price = float(seg.max())
    if recent_sw_lows:
        sl_idx, sl_price = recent_sw_lows[-1]
    else:
        seg = low[n - 23:n - 3]
        sl_idx = int(n - 23 + int(np.argmin(seg)))
        sl_price = float(seg.min())

    bos: Optional[str] = None
    bos_level: Optional[float] = None
    for j in range(max(1, n - 5), n):
        if close[j - 1] <= sh_price < close[j]:
            bos, bos_level = "bullish", sh_price
        if close[j - 1] >= sl_price > close[j]:
            bos, bos_level = "bearish", sl_price

    choch: Optional[str] = None
    choch_level: Optional[float] = None
    if bos == "bullish" and (trend == "downtrend" or lh > hh):
        choch, choch_level = "bullish", sh_price
    elif bos == "bearish" and (trend == "uptrend" or hh > lh):
        choch, choch_level = "bearish", sl_price
    elif trend == "downtrend" and price > sh_price:
        choch, choch_level = "bullish", sh_price
    elif trend == "uptrend" and price < sl_price:
        choch, choch_level = "bearish", sl_price

    # Liquidity sweep: wick takes out the swing level but the candle closes back inside.
    sweep: Optional[str] = None
    sweep_level: Optional[float] = None
    for j in range(max(1, n - 3), n):
        if low[j] < sl_price < close[j]:
            sweep, sweep_level = "bullish", sl_price
        if high[j] > sh_price > close[j]:
            sweep, sweep_level = "bearish", sh_price

    # False breakout: a close beyond the level that gets reclaimed within 3 bars.
    false_breakout: Optional[str] = None
    false_breakout_level: Optional[float] = None
    for j in range(max(1, n - 6), n - 1):
        if close[j] > sh_price and close[-1] < sh_price:
            false_breakout, false_breakout_level = "bearish", sh_price
        if close[j] < sl_price and close[-1] > sl_price:
            false_breakout, false_breakout_level = "bullish", sl_price

    all_highs = highs + [float(x) for x in high[-20:]]
    all_lows = lows + [float(x) for x in low[-20:]]
    resistance = _nearest_above(all_highs, price) or safe_float(float(high[-20:].max()))
    support = _nearest_below(all_lows, price) or safe_float(float(low[-20:].min()))

    range_high = float(high[-20:].max())
    range_low = float(low[-20:].min())
    range_frac = (range_high - range_low) / price if price > 0 else None
    atr_pct = None
    if "atr_pct" in df.columns:
        atr_pct = safe_float(df["atr_pct"].iloc[-1])
    consolidation = False
    if range_frac is not None and atr_pct is not None and atr_pct > 0:
        consolidation = bool(range_frac < 2.5 * (atr_pct / 100.0))
    bb_squeeze = bool(df["bb_squeeze"].iloc[-1]) if "bb_squeeze" in df.columns and not pd.isna(df["bb_squeeze"].iloc[-1]) else False

    return {
        "available": True,
        "swing_lookback": swing_lookback,
        "trend": trend,
        "hh": hh,
        "hl": hl,
        "lh": lh,
        "ll": ll,
        "last_swing_high": {"index": int(sh_idx), "price": safe_float(sh_price)},
        "last_swing_low": {"index": int(sl_idx), "price": safe_float(sl_price)},
        "bos": bos,
        "bos_level": safe_float(bos_level),
        "choch": choch,
        "choch_level": safe_float(choch_level),
        "sweep": sweep,
        "sweep_level": safe_float(sweep_level),
        "false_breakout": false_breakout,
        "false_breakout_level": safe_float(false_breakout_level),
        "support": safe_float(support),
        "resistance": safe_float(resistance),
        "consolidation": consolidation,
        "bb_squeeze": bb_squeeze,
        "range_pct": safe_float(range_frac * 100.0 if range_frac is not None else None),
        "price": safe_float(price),
        "high_20": safe_float(range_high),
        "low_20": safe_float(range_low),
    }


def structure_bias(struct: Dict[str, Any]) -> Tuple[int, List[str]]:
    """Convert structure metrics into a directional score (-100..100) plus notes."""
    if not struct.get("available"):
        return 0, ["structure unavailable"]
    score = 0
    notes: List[str] = []

    trend = struct.get("trend")
    if trend == "uptrend":
        score += 25
        notes.append("Higher highs and higher lows (uptrend)")
    elif trend == "downtrend":
        score -= 25
        notes.append("Lower highs and lower lows (downtrend)")

    if struct.get("bos") == "bullish":
        score += 35
        notes.append(f"Bullish break of structure above {struct.get('bos_level')}")
    elif struct.get("bos") == "bearish":
        score -= 35
        notes.append(f"Bearish break of structure below {struct.get('bos_level')}")

    if struct.get("choch") == "bullish":
        score += 20
        notes.append("Bullish change of character (reversal candidate)")
    elif struct.get("choch") == "bearish":
        score -= 20
        notes.append("Bearish change of character (reversal candidate)")

    if struct.get("sweep") == "bullish":
        score += 18
        notes.append("Liquidity sweep below swing low, reclaimed (bullish)")
    elif struct.get("sweep") == "bearish":
        score -= 18
        notes.append("Liquidity sweep above swing high, rejected (bearish)")

    if struct.get("false_breakout") == "bullish":
        score += 15
        notes.append("Failed breakdown (false breakout below support)")
    elif struct.get("false_breakout") == "bearish":
        score -= 15
        notes.append("Failed breakout above resistance (false breakout)")

    return int(np.clip(score, -100, 100)), notes
