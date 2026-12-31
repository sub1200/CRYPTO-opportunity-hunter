"""Market regime: BTC trend, BTC volatility, risk-off detection, BTC correlation."""
from __future__ import annotations

from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

from .indicators import compute_indicators, safe_float


def analyze_regime(btc_df: Optional[pd.DataFrame], alt_df: Optional[pd.DataFrame] = None) -> Dict[str, Any]:
    if btc_df is None or len(btc_df) < 60:
        return {
            "available": False,
            "market_condition": "unknown",
            "btc_trend": "unknown",
            "risk_off": False,
            "reasons": ["BTC reference data unavailable"],
            "unavailable": ["btc_data"],
        }
    df = btc_df if "ema_200" in btc_df.columns else compute_indicators(btc_df)
    close = df["close"].astype(float)
    price = float(close.iloc[-1])
    ema50 = safe_float(df["ema_50"].iloc[-1]) or price
    ema200 = safe_float(df["ema_200"].iloc[-1]) or price
    slope = safe_float(df["ema200_slope"].iloc[-1]) or 0.0
    atr_pct = safe_float(df["atr_pct"].iloc[-1]) or 0.0

    if price > ema200 and ema50 > ema200 and slope > 0:
        trend = "bullish"
    elif price < ema200 and ema50 < ema200 and slope < 0:
        trend = "bearish"
    else:
        trend = "neutral"

    change_1h = (price / float(close.iloc[-2]) - 1.0) * 100.0 if len(close) >= 2 else 0.0
    change_4h = (price / float(close.iloc[-5]) - 1.0) * 100.0 if len(close) >= 5 else 0.0
    change_24h = (price / float(close.iloc[-25]) - 1.0) * 100.0 if len(close) >= 25 else change_4h

    atr_series = df["atr_pct"].dropna()
    vol_percentile = None
    if len(atr_series) >= 30:
        tail = atr_series.iloc[-200:] if len(atr_series) > 200 else atr_series
        vol_percentile = float((tail <= tail.iloc[-1]).mean())
    vol_regime = "normal"
    if vol_percentile is not None:
        if vol_percentile >= 0.8:
            vol_regime = "high"
        elif vol_percentile <= 0.25:
            vol_regime = "low"

    risk_off = bool(
        change_1h <= -2.0
        or change_24h <= -6.0
        or (trend == "bearish" and vol_regime == "high")
    )
    if risk_off:
        condition = "risk-off"
    elif trend == "bullish" and vol_regime != "high":
        condition = "risk-on"
    else:
        condition = "neutral"

    correlation = None
    if alt_df is not None and len(alt_df) >= 40:
        try:
            joined = pd.DataFrame(
                {"btc": close.pct_change(), "alt": alt_df["close"].astype(float).pct_change()}
            ).dropna()
            if len(joined) >= 30:
                corr = joined["btc"].tail(60).corr(joined["alt"].tail(60))
                correlation = safe_float(corr, 3)
        except (ValueError, KeyError):
            correlation = None

    reasons = [
        f"BTC trend is {trend} (price {'above' if price > ema200 else 'below'} EMA200, EMA200 slope {slope:.2f}%)",
        f"BTC 1h change {change_1h:.2f}%, 24h change {change_24h:.2f}%",
        f"BTC volatility regime: {vol_regime}" + (f" (percentile {vol_percentile:.0f})" if vol_percentile is not None else ""),
    ]
    if risk_off:
        reasons.append("Market-wide risk-off conditions detected")

    return {
        "available": True,
        "btc_price": safe_float(price),
        "btc_trend": trend,
        "btc_trend_strength": safe_float(abs(slope), 3),
        "btc_ema50": safe_float(ema50),
        "btc_ema200": safe_float(ema200),
        "btc_change_1h_pct": safe_float(change_1h, 3),
        "btc_change_4h_pct": safe_float(change_4h, 3),
        "btc_change_24h_pct": safe_float(change_24h, 3),
        "btc_volatility_pct": safe_float(atr_pct, 3),
        "volatility_percentile": safe_float(vol_percentile, 3),
        "volatility_regime": vol_regime,
        "risk_off": risk_off,
        "market_condition": condition,
        "correlation_with_btc": correlation,
        "reasons": reasons,
        "unavailable": [],
    }


def regime_evidence(regime: Dict[str, Any], direction: str) -> Dict[str, Any]:
    if not regime or not regime.get("available"):
        return {
            "available": False,
            "score": 0.0,
            "reasons": [],
            "warnings": ["BTC market regime data unavailable"],
            "metrics": regime or {},
        }
    score = 55.0
    reasons = list(regime.get("reasons") or [])[:2]
    warnings = []
    long = direction == "LONG"
    trend = regime.get("btc_trend")
    vol = regime.get("volatility_regime")
    risk_off = regime.get("risk_off", False)
    change_1h = regime.get("btc_change_1h_pct") or 0.0
    corr = regime.get("correlation_with_btc")

    if long:
        if trend == "bullish":
            score += 15
        elif trend == "bearish":
            score -= 20
            warnings.append("BTC trend is bearish — longs fight the market")
        if risk_off:
            score -= 20
            warnings.append("Risk-off conditions: long setups have lower odds")
        if abs(change_1h) >= 2.0 and change_1h < 0:
            score -= 8
        if vol == "high":
            score -= 8
            warnings.append("High BTC volatility")
    else:
        if trend == "bearish":
            score += 12
        elif trend == "bullish":
            score -= 12
            warnings.append("BTC trend is bullish — shorts fight the market")
        if risk_off:
            score += 8
        if vol == "high":
            score -= 5
            warnings.append("High BTC volatility")
        if change_1h <= -2.0:
            score += 6
    if corr is not None and corr > 0.75:
        if long and trend == "bearish":
            score -= 6
            warnings.append(f"High BTC correlation ({corr:.2f}) amplifies downside")
        if (not long) and trend == "bullish":
            score -= 6
    score = max(0.0, min(100.0, score))
    return {
        "available": True,
        "score": round(score, 1),
        "reasons": reasons,
        "warnings": warnings,
        "metrics": regime,
    }
