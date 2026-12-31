"""Volume, liquidity and order-flow evidence.

Nothing here invents data: order-book imbalance, CVD and volume profile are only
returned when real inputs exist, otherwise the result is explicitly unavailable.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from .indicators import safe_float


def rvol(volume: pd.Series, lookback: int = 20) -> Optional[float]:
    """Relative volume of the latest bar vs mean of the previous `lookback` bars."""
    if len(volume) < lookback + 2:
        return None
    current = float(volume.iloc[-1])
    baseline = float(volume.iloc[-(lookback + 1):-1].mean())
    if baseline <= 0:
        return None
    return current / baseline


def volume_stats(df: pd.DataFrame) -> Dict[str, Any]:
    vol = df["volume"].astype(float)
    out: Dict[str, Any] = {"available": True, "unavailable": []}
    if len(df) < 25:
        return {"available": False, "unavailable": ["insufficient_history"], "bars": len(df)}

    rv = rvol(vol)
    prev_base = vol.iloc[-(21 + 1):-1].mean()
    prev_bar = float(vol.iloc[-2])
    out["rvol"] = safe_float(rv)
    out["rvol_prev"] = safe_float(prev_bar / prev_base) if prev_base > 0 else None

    mean = float(vol.iloc[-21:-1].mean())
    std = float(vol.iloc[-21:-1].std(ddof=0))
    out["volume_zscore"] = safe_float((float(vol.iloc[-1]) - mean) / std) if std > 0 else None

    sma5 = float(vol.iloc[-5:].mean())
    sma20 = float(vol.iloc[-20:].mean())
    out["volume_acceleration"] = safe_float(sma5 / sma20) if sma20 > 0 else None
    out["acceleration"] = out["volume_acceleration"]

    obv = df["obv"] if "obv" in df.columns else None
    if obv is not None and len(obv) >= 15:
        delta = float(obv.iloc[-1] - obv.iloc[-10])
        scale = float(vol.iloc[-10:].sum()) or 1.0
        out["obv_slope_10"] = safe_float(delta / scale)
    else:
        out["obv_slope_10"] = None
        out["unavailable"].append("obv")

    # volume divergence: price makes a new 20-bar high/low while OBV does not confirm
    if obv is not None and len(df) >= 30:
        window = df.iloc[-20:]
        obv_w = obv.iloc[-20:]
        price_high_now = float(window["close"].iloc[-1]) >= float(window["close"].max()) - 1e-12
        price_low_now = float(window["close"].iloc[-1]) <= float(window["close"].min()) + 1e-12
        obv_high_now = float(obv_w.iloc[-1]) >= float(obv_w.max()) - 1e-12
        obv_low_now = float(obv_w.iloc[-1]) <= float(obv_w.min()) + 1e-12
        if price_high_now and not obv_high_now:
            out["divergence"] = "bearish"
        elif price_low_now and not obv_low_now:
            out["divergence"] = "bullish"
        else:
            out["divergence"] = None
    else:
        out["divergence"] = None

    out["spike"] = bool((rv or 0) >= 2.0)
    return out


def volume_profile(df: pd.DataFrame, bins: int = 24) -> Dict[str, Any]:
    """Approximate volume profile from candles (uniform distribution inside each bar)."""
    if len(df) < 30:
        return {"available": False, "unavailable": ["insufficient_history"]}
    try:
        low = float(df["low"].min())
        high = float(df["high"].max())
        if high <= low:
            return {"available": False, "unavailable": ["flat_range"]}
        edges = np.linspace(low, high, bins + 1)
        hist = np.zeros(bins, dtype=float)
        lows = df["low"].to_numpy(dtype=float)
        highs = df["high"].to_numpy(dtype=float)
        vols = df["volume"].to_numpy(dtype=float)
        for lo, hi, v in zip(lows, highs, vols):
            if hi <= lo:
                idx = min(int((lo - low) / (high - low) * bins), bins - 1)
                hist[max(idx, 0)] += v
                continue
            start = int(np.clip((lo - low) / (high - low) * bins, 0, bins - 1))
            end = int(np.clip((hi - low) / (high - low) * bins, 0, bins - 1))
            span = end - start + 1
            hist[start:end + 1] += v / span
        total = hist.sum()
        if total <= 0:
            return {"available": False, "unavailable": ["zero_volume"]}
        centers = (edges[:-1] + edges[1:]) / 2.0
        poc_idx = int(np.argmax(hist))
        # 70% value area expanding from POC
        target = total * 0.7
        included = hist[poc_idx]
        lo_i = hi_i = poc_idx
        while included < target and (lo_i > 0 or hi_i < bins - 1):
            left = hist[lo_i - 1] if lo_i > 0 else -1.0
            right = hist[hi_i + 1] if hi_i < bins - 1 else -1.0
            if right >= left:
                hi_i += 1
                included += hist[hi_i]
            else:
                lo_i -= 1
                included += hist[lo_i]
        last_close = float(df["close"].iloc[-1])
        return {
            "available": True,
            "poc": safe_float(centers[poc_idx], 8),
            "value_area_low": safe_float(centers[lo_i], 8),
            "value_area_high": safe_float(centers[hi_i], 8),
            "price_above_poc": bool(last_close > centers[poc_idx]),
            "price_in_value_area": bool(centers[lo_i] <= last_close <= centers[hi_i]),
            "high_volume_nodes": [safe_float(centers[i], 8) for i in np.argsort(hist)[-3:][::-1]],
        }
    except (ValueError, IndexError, ZeroDivisionError):
        return {"available": False, "unavailable": ["profile_error"]}


def orderbook_imbalance(orderbook: Optional[Dict[str, Any]], depth_pct: float = 1.0) -> Dict[str, Any]:
    """Bid/ask imbalance inside `depth_pct` percent of mid price."""
    if not orderbook or not orderbook.get("bids") or not orderbook.get("asks"):
        return {"available": False, "unavailable": ["orderbook_missing"]}
    try:
        bids = orderbook["bids"]
        asks = orderbook["asks"]
        best_bid = float(bids[0][0])
        best_ask = float(asks[0][0])
        mid = (best_bid + best_ask) / 2.0
        if mid <= 0:
            return {"available": False, "unavailable": ["bad_orderbook"]}
        lo = mid * (1.0 - depth_pct / 100.0)
        hi = mid * (1.0 + depth_pct / 100.0)
        bid_vol = sum(float(p) * float(a) for p, a, *_ in bids if float(p) >= lo)
        ask_vol = sum(float(p) * float(a) for p, a, *_ in asks if float(p) <= hi)
        total = bid_vol + ask_vol
        if total <= 0:
            return {"available": False, "unavailable": ["empty_depth"]}
        return {
            "available": True,
            "bid_volume": safe_float(bid_vol, 2),
            "ask_volume": safe_float(ask_vol, 2),
            "imbalance": safe_float((bid_vol - ask_vol) / total),  # -1..1
            "spread_pct": safe_float((best_ask - best_bid) / mid * 100.0),
            "concentration_top10": liquidity_concentration(orderbook),
        }
    except (IndexError, TypeError, ValueError):
        return {"available": False, "unavailable": ["bad_orderbook"]}


def liquidity_concentration(orderbook: Dict[str, Any], top_n: int = 10) -> Optional[float]:
    """Share of top-N price levels in total visible book volume (higher = thinner book)."""
    try:
        bids = orderbook["bids"][:top_n]
        asks = orderbook["asks"][:top_n]
        all_levels = [float(p) * float(a) for p, a, *_ in bids + asks]
        total = sum(float(p) * float(a) for p, a, *_ in orderbook["bids"] + orderbook["asks"])
        if total <= 0:
            return None
        return safe_float(sum(all_levels) / total)
    except (IndexError, TypeError, ValueError, KeyError):
        return None


def cvd_from_trades(trades: Optional[List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Cumulative volume delta from recent public trades when side is reported.

    Only computed when trades carry a reliable `side`. Otherwise returns unavailable.
    """
    if not trades:
        return {"available": False, "unavailable": ["trades_missing"]}
    buy = sell = 0.0
    count = 0
    for t in trades:
        side = t.get("side")
        amount = t.get("amount")
        if side not in ("buy", "sell") or amount is None:
            continue
        try:
            amt = float(amount)
        except (TypeError, ValueError):
            continue
        if side == "buy":
            buy += amt
        else:
            sell += amt
        count += 1
    if count < 10:
        return {"available": False, "unavailable": ["trades_side_missing"]}
    total = buy + sell
    return {
        "available": True,
        "buy_volume": safe_float(buy, 4),
        "sell_volume": safe_float(sell, 4),
        "delta": safe_float(buy - sell, 4),
        "delta_ratio": safe_float((buy - sell) / total) if total > 0 else None,
        "trades_used": count,
    }
