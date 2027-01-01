"""Signal generation, trade plans, invalidation and lifecycle evaluation."""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from .config import HOLDING_PERIODS, Settings, get_settings
from .models import ScoreBreakdown, SignalDocument, TimeframeView, TradePlan, utcnow_iso

STATUS_RANK = {"ACTIVE": 0, "TP1": 1, "TP2": 2, "TP3": 3}


def build_trade_plan(
    direction: str,
    price: float,
    atr: Optional[float],
    structure: Optional[Dict[str, Any]],
    settings: Optional[Settings] = None,
) -> TradePlan:
    settings = settings or get_settings()
    price = float(price)
    atr = float(atr) if atr and atr > 0 else price * 0.01
    long = direction == "LONG"
    sign = 1.0 if long else -1.0
    structure = structure or {}
    swing_low = (structure.get("last_swing_low") or {}).get("price")
    swing_high = (structure.get("last_swing_high") or {}).get("price")
    support = structure.get("support")
    resistance = structure.get("resistance")

    if long:
        if support and price - 1.0 * atr <= support < price:
            entry_low = max(float(support), price - 1.0 * atr)
        else:
            entry_low = price - 0.6 * atr
        entry_low = min(entry_low, price - 0.2 * atr)
        entry_high = price
        stop_struct = None
        if swing_low and swing_low < entry_low:
            stop_struct = float(swing_low) - 0.25 * atr
        stop_atr = entry_low - 1.5 * atr
        stop_loss = min(stop_struct, stop_atr) if stop_struct else stop_atr
    else:
        if resistance and price < resistance <= price + 1.0 * atr:
            entry_high = min(float(resistance), price + 1.0 * atr)
        else:
            entry_high = price + 0.6 * atr
        entry_high = max(entry_high, price + 0.2 * atr)
        entry_low = price
        stop_struct = None
        if swing_high and swing_high > entry_high:
            stop_struct = float(swing_high) + 0.25 * atr
        stop_atr = entry_high + 1.5 * atr
        stop_loss = max(stop_struct, stop_atr) if stop_struct else stop_atr

    entry_mid = (entry_low + entry_high) / 2.0
    risk = abs(entry_mid - stop_loss)
    if risk <= 0 or risk / entry_mid > 0.15:
        # Degenerate geometry: fall back to a pure ATR stop.
        stop_loss = entry_mid - sign * 1.5 * atr
        risk = abs(entry_mid - stop_loss)
    rrs = list(settings.rr_targets)
    tp1 = entry_mid + sign * rrs[0] * risk
    tp2 = entry_mid + sign * rrs[1] * risk
    tp3 = entry_mid + sign * rrs[2] * risk
    risk_pct = risk / entry_mid * 100.0 if entry_mid else 0.0
    rr1 = abs(tp1 - entry_mid) / risk if risk > 0 else 0.0
    return TradePlan(
        direction=direction,
        entry_low=round(entry_low, 8),
        entry_high=round(entry_high, 8),
        entry_mid=round(entry_mid, 8),
        stop_loss=round(stop_loss, 8),
        tp1=round(tp1, 8),
        tp2=round(tp2, 8),
        tp3=round(tp3, 8),
        risk_reward=round(rr1, 2),
        risk_pct=round(risk_pct, 3),
        atr=round(atr, 8),
        rr_targets=rrs,
    )


def _signal_id(exchange: str, market_type: str, symbol: str, direction: str, created_at: str) -> str:
    raw = f"{exchange}:{market_type}:{symbol}:{direction}:{created_at[:13]}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _determine_state(direction: str, views: Dict[str, TimeframeView]) -> str:
    long = direction == "LONG"
    htf = views.get("4h") or views.get("2h") or views.get("1h")
    mtf = views.get("1h") or views.get("15m")
    ltf = views.get("15m") or views.get("5m")

    def bos(v: Optional[TimeframeView]) -> bool:
        return bool(v and v.structure.get("bos") == ("bullish" if long else "bearish"))

    def choch(v: Optional[TimeframeView]) -> bool:
        return bool(v and v.structure.get("choch") == ("bullish" if long else "bearish"))

    htf_trend = htf.structure.get("trend") if htf else None
    htf_aligned = htf_trend == ("uptrend" if long else "downtrend")
    if choch(mtf) and htf and not htf_aligned and htf_trend in ("uptrend", "downtrend"):
        return "REVERSAL"
    if bos(htf) or bos(mtf):
        return "CONFIRMED"
    if htf_aligned and mtf and mtf.structure.get("trend") == htf_trend and ltf and ltf.bias != "neutral":
        return "CONTINUATION"
    return "EARLY"


def _dedupe(items: List[str], limit: int) -> List[str]:
    seen = set()
    out: List[str] = []
    for it in items:
        if not it or it in seen:
            continue
        seen.add(it)
        out.append(it)
        if len(out) >= limit:
            break
    return out


def generate_signal(
    symbol: str,
    exchange: str,
    market_type: str,
    views: Dict[str, TimeframeView],
    agg: Dict[str, Any],
    components: Dict[str, Any],
    breakdown: ScoreBreakdown,
    confidence: float,
    regime: Optional[Dict[str, Any]] = None,
    derivatives: Optional[Dict[str, Any]] = None,
    settings: Optional[Settings] = None,
    created_at: Optional[str] = None,
    news_items: Optional[List[Dict[str, Any]]] = None,
) -> Optional[SignalDocument]:
    """Return a SignalDocument only when evidence clears configured thresholds."""
    settings = settings or get_settings()
    direction = agg.get("direction")
    if direction not in ("LONG", "SHORT"):
        return None
    if breakdown.total < settings.min_score:
        return None
    if float(agg.get("agreement", 0.0)) < settings.min_agreement:
        return None
    dq = components.get("data_quality")
    if dq is None or not dq.available or dq.score < 40:
        return None
    if dq.metrics.get("missing") and len(dq.metrics["missing"]) > 3:
        return None

    plan_view = views.get(agg.get("plan_tf") or "") or views.get(agg.get("dominant_tf") or "")
    if plan_view is None:
        return None
    price = float(plan_view.price or plan_view.indicators.get("price") or 0.0)
    if price <= 0:
        return None
    atr = plan_view.indicators.get("atr")
    plan = build_trade_plan(direction, price, atr, plan_view.structure, settings)
    state = _determine_state(direction, views)
    created_at = created_at or utcnow_iso()

    reasons_for: List[str] = []
    for key in ("market_structure", "volume_liquidity", "technicals", "multi_timeframe", "derivatives", "market_regime"):
        ev = components.get(key)
        if ev and ev.available:
            reasons_for.extend(ev.reasons[:2])

    reasons_may_fail: List[str] = []
    for key in ("technicals", "volume_liquidity", "derivatives", "market_regime", "multi_timeframe"):
        ev = components.get(key)
        if ev and ev.warnings:
            reasons_may_fail.extend(ev.warnings[:2])
    if state == "EARLY":
        reasons_may_fail.append("Early setup: requires follow-through volume; failure to hold the entry zone invalidates it")
    if state == "REVERSAL":
        reasons_may_fail.append("Counter-trend reversal candidate — higher failure rate if the larger trend resumes")
    if agg.get("opposing"):
        reasons_may_fail.append("Timeframes opposing: " + ", ".join(agg["opposing"]))

    dom = agg.get("dominant_tf") or "1h"
    invalidation = [
        f"Close beyond stop loss {plan.stop_loss}",
        f"Opposite break of structure on {dom}",
        "Volume dries up (RVOL below 0.8 for 3 consecutive candles on 1h)",
        "BTC 1h trend flips against the trade" if direction == "LONG" else "BTC 1h trend flips bullish against the short",
    ]
    if state == "REVERSAL":
        invalidation.append("Failure to reclaim the broken structure level")

    btc_condition = {}
    if regime:
        btc_condition = {
            "available": regime.get("available", False),
            "market_condition": regime.get("market_condition"),
            "btc_trend": regime.get("btc_trend"),
            "btc_change_1h_pct": regime.get("btc_change_1h_pct"),
            "btc_change_24h_pct": regime.get("btc_change_24h_pct"),
            "volatility_regime": regime.get("volatility_regime"),
            "risk_off": regime.get("risk_off"),
            "correlation_with_btc": regime.get("correlation_with_btc"),
        }

    confidence_notes = breakdown.confidence_notes or []
    breakdown = breakdown.model_copy(update={"confidence": confidence})
    freshness = (components["data_quality"].metrics or {}).get("freshness_sec")

    doc = SignalDocument(
        id=_signal_id(exchange, market_type, symbol, direction, created_at),
        created_at=created_at,
        updated_at=created_at,
        symbol=symbol,
        exchange=exchange,
        market_type=market_type,
        direction=direction,
        state=state,
        status="ACTIVE",
        opportunity_score=breakdown.total,
        category=breakdown.category,
        confidence=confidence,
        price=price,
        plan=plan,
        holding_period=HOLDING_PERIODS.get(dom, "4-12 hours"),
        timeframes_supported=list(agg.get("supporting") or []),
        timeframe_bias=dict(agg.get("tf_votes") or {}),
        evidence={k: v for k, v in components.items()},
        score_breakdown=breakdown.model_copy(update={"confidence_notes": confidence_notes}),
        btc_condition=btc_condition,
        data_freshness_sec=int(freshness) if freshness is not None else None,
        invalidation_conditions=invalidation,
        reasons_for_signal=_dedupe(reasons_for, 8),
        reasons_signal_may_fail=_dedupe(reasons_may_fail, 8),
        news=(news_items[0] if news_items else None),
        news_items=news_items or [],
    )
    return doc


def price_extended(plan: TradePlan, price: float, direction: str) -> bool:
    """True when price ran too far away from the entry zone to chase."""
    buffer_ = 0.5 * plan.atr
    if direction == "LONG":
        return price > plan.entry_high + buffer_
    return price < plan.entry_low - buffer_


def evaluate_signal(signal: Dict[str, Any], price: float, opposite_structure: bool = False) -> Dict[str, Any]:
    """Advance a signal's lifecycle from a new price. Never invents fills."""
    status = str(signal.get("status", "ACTIVE")).upper()
    plan = signal["plan"]
    long = signal["direction"] == "LONG"
    events: List[str] = []
    if status in ("SL", "INVALIDATED", "EXPIRED", "TP3"):
        return {"status": status, "events": []}

    entry_low, entry_high = float(plan["entry_low"]), float(plan["entry_high"])
    sl, tp1, tp2, tp3 = float(plan["stop_loss"]), float(plan["tp1"]), float(plan["tp2"]), float(plan["tp3"])
    if entry_low <= price <= entry_high:
        events.append("entry_reached")

    if long:
        sl_hit = price <= sl
        reached = 3 if price >= tp3 else 2 if price >= tp2 else 1 if price >= tp1 else 0
    else:
        sl_hit = price >= sl
        reached = 3 if price <= tp3 else 2 if price <= tp2 else 1 if price <= tp1 else 0

    new_status = status
    if sl_hit:
        new_status = "SL"
        events.append("sl_hit")
    else:
        target_status = ["ACTIVE", "TP1", "TP2", "TP3"][reached]
        if STATUS_RANK.get(target_status, 0) > STATUS_RANK.get(status, 0):
            new_status = target_status
            events.append("tp_hit")
        if opposite_structure and STATUS_RANK.get(new_status, 0) == 0:
            new_status = "INVALIDATED"
            events.append("invalidated")
    return {"status": new_status, "events": events}
