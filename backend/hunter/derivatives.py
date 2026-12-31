"""Derivatives evidence: open interest, funding, long/short ratio.

Every field is optional. When a venue does not expose a metric it is reported as
unavailable — never estimated or fabricated.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .indicators import safe_float


def _num(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        f = float(value)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def analyze_derivatives(
    manager: Any,
    exchange: str,
    market_type: str,
    symbol: str,
    price_change_24h_pct: Optional[float] = None,
    price_change_4h_pct: Optional[float] = None,
    spot_volume_24h: Optional[float] = None,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "available": False,
        "source": f"{exchange}:{market_type}" if market_type == "swap" else f"{exchange}:swap(reference)",
        "unavailable": [],
        "open_interest": None,
        "oi_change_1h_pct": None,
        "oi_change_4h_pct": None,
        "funding_rate_pct": None,
        "funding_rate_annualised_pct": None,
        "long_short_ratio": None,
        "liquidation_24h": None,
        "futures_volume_24h": None,
        "futures_vs_spot_volume": None,
    }
    if market_type != "swap":
        out["unavailable"].append("not_a_derivatives_market")
        return out

    oi_now = manager.fetch_open_interest(exchange, market_type, symbol)
    if oi_now:
        oi_value = _num(oi_now.get("openInterestValue")) or _num(oi_now.get("openInterestAmount"))
        out["open_interest"] = safe_float(oi_value, 4)
    else:
        out["unavailable"].append("open_interest")

    history = manager.fetch_open_interest_history(exchange, market_type, symbol, timeframe="1h", limit=25)
    if history:
        values: List[float] = []
        for point in history:
            v = _num(point.get("openInterestValue")) or _num(point.get("openInterestAmount"))
            if v is not None and v > 0:
                values.append(v)
        if len(values) >= 2:
            if out["open_interest"] is None:
                out["open_interest"] = safe_float(values[-1], 4)
            out["oi_change_1h_pct"] = safe_float((values[-1] / values[-2] - 1.0) * 100.0, 3) if values[-2] else None
            ref = values[-5] if len(values) >= 5 else values[0]
            out["oi_change_4h_pct"] = safe_float((values[-1] / ref - 1.0) * 100.0, 3) if ref else None
        else:
            out["unavailable"].append("open_interest_history")
    else:
        out["unavailable"].append("open_interest_history")

    funding = manager.fetch_funding_rate(exchange, market_type, symbol)
    if funding:
        rate = _num(funding.get("fundingRate"))
        if rate is not None:
            out["funding_rate_pct"] = safe_float(rate * 100.0, 5)
            out["funding_rate_annualised_pct"] = safe_float(rate * 3 * 365 * 100.0, 2)
    if out["funding_rate_pct"] is None:
        out["unavailable"].append("funding_rate")

    ls = manager.fetch_long_short_ratio(exchange, market_type, symbol, timeframe="1h", limit=24)
    if ls:
        last = ls[-1]
        ratio = _num(last.get("longShortRatio")) if isinstance(last, dict) else None
        if ratio is None and isinstance(last, dict):
            longs = _num(last.get("longAccount") or last.get("longSize"))
            shorts = _num(last.get("shortAccount") or last.get("shortSize"))
            if longs is not None and shorts not in (None, 0):
                ratio = longs / shorts
        out["long_short_ratio"] = safe_float(ratio, 3)
    if out["long_short_ratio"] is None:
        out["unavailable"].append("long_short_ratio")

    # Public liquidation feeds are not uniformly available across venues.
    out["unavailable"].append("liquidation_data")

    out["available"] = any(
        out[k] is not None
        for k in ("open_interest", "oi_change_1h_pct", "funding_rate_pct", "long_short_ratio")
    )
    if not out["available"]:
        out["unavailable"].append("derivatives_unavailable")
    return out


def derivatives_evidence(deriv: Dict[str, Any], direction: str) -> Dict[str, Any]:
    """Score derivatives evidence 0-100 for a given direction (LONG/SHORT)."""
    if not deriv or not deriv.get("available"):
        return {
            "available": False,
            "score": 0.0,
            "reasons": [],
            "warnings": ["Derivatives data unavailable for this market"],
            "metrics": deriv or {},
        }
    score = 50.0
    reasons: List[str] = []
    warnings: List[str] = []
    long = direction == "LONG"

    oi_1h = deriv.get("oi_change_1h_pct")
    oi_4h = deriv.get("oi_change_4h_pct")
    price_24h = deriv.get("price_change_24h_pct")
    price_4h = deriv.get("price_change_4h_pct")
    price_4h = price_4h if price_4h is not None else deriv.get("price_change_1h_pct")

    if oi_4h is not None and price_4h is not None:
        if oi_4h > 1.0 and price_4h > 0:
            # OI expanding with rising price: trend participation
            if long:
                score += 12
            reasons.append(f"Open interest +{oi_4h:.1f}% over 4h with price up (new money entering longs)")
        elif oi_4h > 1.0 and price_4h < 0:
            if not long:
                score += 12
            reasons.append(f"Open interest +{oi_4h:.1f}% over 4h with price down (new shorts building)")
        elif oi_4h < -1.0 and price_4h > 0:
            warnings.append("Open interest falling while price rises (short covering, weaker continuation)")
            score -= 5
        elif oi_4h < -1.0 and price_4h < 0:
            warnings.append("Open interest falling while price falls (long liquidation/exit)")
            if long:
                score -= 5
    elif oi_1h is not None:
        reasons.append(f"Open interest changed {oi_1h:.1f}% in the last hour")

    funding = deriv.get("funding_rate_pct")
    if funding is not None:
        if long and funding > 0.05:
            score -= 10
            warnings.append(f"Funding is elevated (+{funding:.3f}% per 8h): crowded longs")
        elif long and funding < -0.02:
            score += 10
            reasons.append(f"Negative funding ({funding:.3f}%) — short crowding can fuel squeezes")
        elif (not long) and funding < -0.05:
            score -= 10
            warnings.append(f"Funding is deeply negative ({funding:.3f}%): crowded shorts")
        elif (not long) and funding > 0.02:
            score += 8
            reasons.append(f"Positive funding ({funding:.3f}%): crowded longs vulnerable to flush")

    ls_ratio = deriv.get("long_short_ratio")
    if ls_ratio is not None:
        if long and ls_ratio > 1.8:
            score -= 8
            warnings.append(f"Long/short ratio {ls_ratio:.2f}: retail heavily long")
        elif long and ls_ratio < 0.7:
            score += 8
            reasons.append(f"Long/short ratio {ls_ratio:.2f}: shorts crowded")
        elif (not long) and ls_ratio < 0.6:
            score -= 8
            warnings.append(f"Long/short ratio {ls_ratio:.2f}: retail heavily short")
        elif (not long) and ls_ratio > 1.5:
            score += 8
            reasons.append(f"Long/short ratio {ls_ratio:.2f}: longs crowded")

    if not reasons:
        reasons.append("Derivatives positioning is neutral")
    score = max(0.0, min(100.0, score))
    return {
        "available": True,
        "score": round(score, 1),
        "reasons": reasons,
        "warnings": warnings,
        "metrics": deriv,
    }
