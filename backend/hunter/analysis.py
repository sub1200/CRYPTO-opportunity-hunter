"""Per-timeframe analysis, multi-timeframe aggregation and evidence building."""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from .config import Settings, get_settings
from .derivatives import derivatives_evidence
from .exchanges import TIMEFRAME_MS
from .indicators import compute_indicators, safe_float
from .models import Evidence, TimeframeView
from .regime import regime_evidence
from .structure import analyze_structure, structure_bias
from .volume import cvd_from_trades, orderbook_imbalance, volume_profile, volume_stats

MIN_BARS = 60


def _clip(value: float, low: float = -100.0, high: float = 100.0) -> float:
    return float(max(low, min(high, value)))


def _signed(x: Optional[float]) -> int:
    if x is None:
        return 0
    return 1 if x > 0 else (-1 if x < 0 else 0)


def analyze_timeframe(df: Optional[pd.DataFrame], timeframe: str) -> TimeframeView:
    if df is None or len(df) < MIN_BARS:
        return TimeframeView(
            timeframe=timeframe,
            bars=0 if df is None else len(df),
            bias="neutral",
            unavailable=["insufficient_history"],
        )
    ind = df if "ema_200" in df.columns else compute_indicators(df)
    last = ind.iloc[-1]
    price = float(last["close"])
    unavailable: List[str] = []

    ema_vals = {}
    for length in (9, 20, 50, 100, 200):
        v = safe_float(last.get(f"ema_{length}"))
        ema_vals[f"ema_{length}"] = v
        if v is None:
            unavailable.append(f"ema_{length}")
    ema9, ema20, ema50, ema100, ema200 = (
        ema_vals["ema_9"], ema_vals["ema_20"], ema_vals["ema_50"], ema_vals["ema_100"], ema_vals["ema_200"]
    )
    rsi_v = safe_float(last.get("rsi_14"))
    macd_v = safe_float(last.get("macd"))
    macd_sig = safe_float(last.get("macd_signal"))
    macd_hist = safe_float(last.get("macd_hist"))
    macd_hist_prev = safe_float(ind["macd_hist"].iloc[-2]) if len(ind) >= 2 else None
    atr_v = safe_float(last.get("atr_14"))
    atr_pct = safe_float(last.get("atr_pct"))
    adx_v = safe_float(last.get("adx_14"))
    pdi = safe_float(last.get("plus_di"))
    mdi = safe_float(last.get("minus_di"))
    bb_upper = safe_float(last.get("bb_upper"))
    bb_mid = safe_float(last.get("bb_mid"))
    bb_lower = safe_float(last.get("bb_lower"))
    bb_bw = safe_float(last.get("bb_bandwidth"))
    bb_pb = safe_float(last.get("bb_percent_b"))
    bb_squeeze = bool(last.get("bb_squeeze")) if not pd.isna(last.get("bb_squeeze")) else None
    vwap_v = safe_float(last.get("vwap"))
    roc5 = safe_float(last.get("roc_5"))
    roc10 = safe_float(last.get("roc_10"))
    mom_accel = safe_float(last.get("mom_accel"))
    ema200_slope = safe_float(last.get("ema200_slope"))
    for name, val in (
        ("rsi_14", rsi_v), ("macd", macd_v), ("atr_14", atr_v), ("adx_14", adx_v),
        ("bb_upper", bb_upper), ("vwap", vwap_v),
    ):
        if val is None and name not in unavailable:
            unavailable.append(name)

    indicators = {
        "ema_9": ema9, "ema_20": ema20, "ema_50": ema50, "ema_100": ema100, "ema_200": ema200,
        "rsi_14": rsi_v, "macd": macd_v, "macd_signal": macd_sig, "macd_hist": macd_hist,
        "atr": atr_v, "atr_pct": atr_pct, "adx_14": adx_v, "plus_di": pdi, "minus_di": mdi,
        "bb_upper": bb_upper, "bb_mid": bb_mid, "bb_lower": bb_lower, "bb_bandwidth": bb_bw,
        "bb_percent_b": bb_pb, "bb_squeeze": bb_squeeze, "vwap": vwap_v, "roc_5": roc5,
        "roc_10": roc10, "momentum_acceleration": mom_accel, "ema200_slope": ema200_slope,
        "price": safe_float(price),
    }

    # ------------------------------------------------------------ technicals
    tech = 0.0
    tech_notes: List[str] = []
    tech_warnings: List[str] = []
    if ema20 is not None and ema50 is not None and ema200 is not None:
        if price > ema20 > ema50 > ema200:
            tech += 30
            tech_notes.append("Bullish EMA stack (price > EMA20 > EMA50 > EMA200)")
        elif price < ema20 < ema50 < ema200:
            tech -= 30
            tech_notes.append("Bearish EMA stack (price < EMA20 < EMA50 < EMA200)")
        else:
            tech += 8 if price > ema200 else -8
            tech += 7 if ema20 > ema50 else -7
            tech_notes.append("Mixed EMA structure")
    if rsi_v is not None:
        if rsi_v >= 55:
            tech += 12
            tech_notes.append(f"RSI {rsi_v:.1f} (>55, bullish momentum)")
        elif rsi_v <= 45:
            tech -= 12
            tech_notes.append(f"RSI {rsi_v:.1f} (<45, bearish momentum)")
        if rsi_v >= 75:
            tech_warnings.append(f"RSI {rsi_v:.1f} overbought — chase risk")
        elif rsi_v <= 25:
            tech_warnings.append(f"RSI {rsi_v:.1f} oversold — bounce risk")
    if macd_hist is not None:
        tech += 10 if macd_hist > 0 else -10
        if macd_hist_prev is not None and abs(macd_hist) > abs(macd_hist_prev) * 1.05:
            tech += 5 if macd_hist > 0 else -5
        tech_notes.append("MACD histogram positive" if macd_hist > 0 else "MACD histogram negative")
    if vwap_v is not None:
        tech += 8 if price > vwap_v else -8
    if adx_v is not None and pdi is not None and mdi is not None and adx_v >= 20:
        tech += 12 if pdi > mdi else -12
        tech_notes.append(f"ADX {adx_v:.1f} with {'+DI' if pdi > mdi else '-DI'} dominant")
        if adx_v >= 40:
            tech_warnings.append("ADX above 40 — trend may be mature")
    if mom_accel is not None:
        tech += 6 if mom_accel > 0 else -6
    tech = _clip(tech)
    technicals = {
        "bias": round(tech, 1),
        "strength": round(abs(tech), 1),
        "notes": tech_notes[:5],
        "warnings": tech_warnings[:3],
        "bb_squeeze": bb_squeeze,
        "roc_5": roc5,
    }

    # ------------------------------------------------------------ volume
    vol_stats = volume_stats(ind)
    vol_strength = 0.0
    vol_notes: List[str] = []
    vol_warnings: List[str] = []
    rv = vol_stats.get("rvol")
    if rv is not None:
        if rv >= 3.0:
            vol_strength += 45
        elif rv >= 2.0:
            vol_strength += 38
        elif rv >= 1.5:
            vol_strength += 28
        elif rv >= 1.2:
            vol_strength += 15
        elif rv < 0.6:
            vol_strength -= 10
        vol_notes.append(f"RVOL {rv:.2f}x")
    accel = vol_stats.get("volume_acceleration")
    if accel is not None:
        if accel >= 1.5:
            vol_strength += 25
        elif accel >= 1.2:
            vol_strength += 15
        elif accel < 0.8:
            vol_strength -= 10
        if accel >= 1.2:
            vol_notes.append(f"Volume acceleration {accel:.2f}x (5-bar vs 20-bar)")
    obv_slope = vol_stats.get("obv_slope_10")
    if obv_slope is not None:
        if obv_slope > 0.05:
            vol_strength += 20
        elif obv_slope > 0:
            vol_strength += 8
        elif obv_slope < -0.05:
            vol_strength -= 20
        elif obv_slope < 0:
            vol_strength -= 8
    if vol_stats.get("spike"):
        vol_strength += 15
    vol_strength = float(max(0.0, min(100.0, vol_strength)))
    divergence = vol_stats.get("divergence")
    if divergence == "bearish":
        vol_warnings.append("Bearish volume divergence (price high without OBV confirmation)")
    elif divergence == "bullish":
        vol_warnings.append("Bullish volume divergence (price low without OBV confirmation)")

    # Directional volume: strength signed by OBV slope / 5-bar price change
    if obv_slope is not None and abs(obv_slope) > 0.01:
        v_dir = _signed(obv_slope)
    elif roc5 is not None:
        v_dir = _signed(roc5)
    else:
        v_dir = 0
    vol_bias = vol_strength * v_dir
    if divergence == "bearish":
        vol_bias -= 20
    elif divergence == "bullish":
        vol_bias += 20
    vol_bias = _clip(vol_bias)
    volume = {
        "available": bool(vol_stats.get("available")),
        "rvol": rv,
        "rvol_prev": vol_stats.get("rvol_prev"),
        "volume_zscore": vol_stats.get("volume_zscore"),
        "acceleration": accel,
        "obv_slope": obv_slope,
        "divergence": divergence,
        "spike": vol_stats.get("spike"),
        "strength": round(vol_strength, 1),
        "bias": round(vol_bias, 1),
        "notes": vol_notes,
        "warnings": vol_warnings,
        "profile": volume_profile(ind) if len(ind) >= 60 else {"available": False},
    }

    # ------------------------------------------------------------ structure
    struct = analyze_structure(ind)
    s_bias, s_notes = structure_bias(struct)
    struct["bias"] = s_bias
    struct["notes"] = s_notes[:6]
    struct["timeframe"] = timeframe

    signed = round(0.40 * s_bias + 0.30 * tech + 0.30 * vol_bias, 1)
    if signed >= 15:
        bias = "bullish"
    elif signed <= -15:
        bias = "bearish"
    else:
        bias = "neutral"

    last_ts = int(ind["ts"].iloc[-1]) if "ts" in ind.columns else None
    return TimeframeView(
        timeframe=timeframe,
        bias=bias,
        strength=round(abs(signed), 1),
        signed_score=signed,
        indicators=indicators,
        structure=struct,
        volume=volume,
        technicals=technicals,
        unavailable=unavailable,
        last_candle_ts=last_ts,
        bars=len(ind),
        price=safe_float(price),
    )


def aggregate_views(views: Dict[str, TimeframeView], settings: Optional[Settings] = None) -> Dict[str, Any]:
    """Weighted multi-timeframe vote. Disagreement is expected and reduces agreement."""
    settings = settings or get_settings()
    total_w = 0.0
    weighted = 0.0
    bull_w = 0.0
    bear_w = 0.0
    bull_tfs: List[str] = []
    bear_tfs: List[str] = []
    neutral: List[str] = []
    missing: List[str] = []
    best_tf = None
    best_strength = -1.0
    tf_votes: Dict[str, str] = {}

    for tf in settings.timeframes:
        v = views.get(tf)
        if v is None or v.bars < MIN_BARS:
            missing.append(tf)
            continue
        w = settings.tf_weight(tf)
        total_w += w
        weighted += w * v.signed_score
        tf_votes[tf] = v.bias
        if v.signed_score >= 15:
            bull_w += w
            bull_tfs.append(tf)
        elif v.signed_score <= -15:
            bear_w += w
            bear_tfs.append(tf)
        else:
            neutral.append(tf)
        if v.strength >= 25 and v.strength > best_strength:
            best_strength = v.strength
            best_tf = tf

    if total_w <= 0:
        return {
            "direction": None, "net_score": 0.0, "agreement": 0.0, "supporting": [], "opposing": [],
            "neutral": [], "missing": missing, "dominant_tf": None, "plan_tf": None, "tf_votes": tf_votes,
            "total_weight": 0.0,
        }

    net = weighted / total_w
    if net > 0:
        direction = "LONG"
        agreement = bull_w / total_w
        supporting, opposing = bull_tfs, bear_tfs
    elif net < 0:
        direction = "SHORT"
        agreement = bear_w / total_w
        supporting, opposing = bear_tfs, bull_tfs
    else:
        direction = None
        agreement = 0.0
        supporting, opposing = [], []

    dominant = best_tf
    if supporting:
        dominant = max(supporting, key=lambda tf: settings.tf_weight(tf))
    plan_tf = next((tf for tf in ("1h", "15m", "30m", "5m") if tf in views and views[tf].bars >= MIN_BARS), dominant)
    return {
        "direction": direction,
        "net_score": round(net, 2),
        "agreement": round(agreement, 3),
        "supporting": supporting,
        "opposing": opposing,
        "neutral": neutral,
        "missing": missing,
        "dominant_tf": dominant,
        "plan_tf": plan_tf,
        "tf_votes": tf_votes,
        "total_weight": total_w,
    }


# --------------------------------------------------------------------------- evidence
def _aligned(value: float, direction: str) -> float:
    """Map a -100..100 directional bias to a 0..100 score aligned with direction."""
    return 50.0 + 0.5 * (value if direction == "LONG" else -value)


def build_components(
    views: Dict[str, TimeframeView],
    agg: Dict[str, Any],
    derivatives: Optional[Dict[str, Any]] = None,
    regime: Optional[Dict[str, Any]] = None,
    orderbook: Optional[Dict[str, Any]] = None,
    cvd: Optional[Dict[str, Any]] = None,
    profile_volume: Optional[float] = None,
    settings: Optional[Settings] = None,
    now: Optional[float] = None,
) -> Dict[str, Evidence]:
    settings = settings or get_settings()
    now = now or time.time()
    direction = agg.get("direction")
    if not direction:
        return {}
    long = direction == "LONG"
    components: Dict[str, Evidence] = {}

    # ------------------------------------------------------------ volume & liquidity
    reasons: List[str] = []
    warnings: List[str] = []
    weighted = 0.0
    w_sum = 0.0
    best_tf = None
    best_rvol = 0.0
    for tf, v in views.items():
        if v.bars < MIN_BARS or not v.volume.get("available"):
            continue
        w = settings.tf_weight(tf)
        weighted += w * _aligned(float(v.volume.get("bias", 0.0)), direction)
        w_sum += w
        rv = v.volume.get("rvol") or 0.0
        if rv > best_rvol:
            best_rvol = rv
            best_tf = tf
    vol_score = weighted / w_sum if w_sum else 50.0
    if best_tf:
        v = views[best_tf]
        rv = v.volume.get("rvol")
        accel = v.volume.get("acceleration")
        if rv is not None:
            reasons.append(f"RVOL {rv:.2f}x on {best_tf}" + (f", volume acceleration {accel:.2f}x" if accel else ""))
        if v.volume.get("notes"):
            reasons.extend(v.volume["notes"][:2])
    for tf, v in views.items():
        div = v.volume.get("divergence")
        if div == ("bearish" if long else "bullish"):
            warnings.append(f"{tf} volume divergence against {direction}")

    ob = orderbook_imbalance(orderbook) if orderbook else {"available": False}
    if ob.get("available"):
        imb = float(ob.get("imbalance") or 0.0)
        ob_aligned = 50.0 + 50.0 * (imb if long else -imb)
        vol_score = 0.80 * vol_score + 0.20 * ob_aligned
        if abs(imb) >= 0.1:
            reasons.append(f"Order book imbalance {imb:+.2f} within 1% of mid")
        if (ob.get("spread_pct") or 0) > 0.2:
            warnings.append("Wide order book spread")
    else:
        warnings.append("Order book snapshot unavailable")

    cvd_res = cvd if cvd is not None else {"available": False}
    if cvd_res.get("available"):
        dr = float(cvd_res.get("delta_ratio") or 0.0)
        cvd_aligned = 50.0 + 50.0 * (dr if long else -dr)
        vol_score = 0.85 * vol_score + 0.15 * cvd_aligned
        reasons.append(f"CVD delta ratio {dr:+.2f} from recent trades")
    else:
        warnings.append("CVD unavailable (no reliable trade-side data)")

    components["volume_liquidity"] = Evidence(
        available=True,
        score=round(float(max(0.0, min(100.0, vol_score))), 1),
        reasons=reasons[:6],
        warnings=warnings[:5],
        metrics={
            "rvol_best": round(best_rvol, 3) if best_rvol else None,
            "rvol_timeframe": best_tf,
            "orderbook": ob,
            "cvd": cvd_res,
            "volume_profile": (views[agg["dominant_tf"]].volume.get("profile") if agg.get("dominant_tf") in views else None),
        },
    )

    # ------------------------------------------------------------ market structure
    s_reasons: List[str] = []
    s_warnings: List[str] = []
    sw = 0.0
    sw_sum = 0.0
    for tf, v in views.items():
        if v.bars < MIN_BARS or not v.structure.get("available"):
            continue
        w = settings.tf_weight(tf) if tf != "5m" else 0.25
        sw_sum += w
        sw += w * _aligned(float(v.structure.get("bias", 0.0)), direction)
    struct_score = sw / sw_sum if sw_sum else 50.0
    for tf in ("4h", "1h", "15m"):
        v = views.get(tf)
        if v and v.structure.get("available"):
            if v.structure.get("bos") == ("bullish" if long else "bearish"):
                s_reasons.append(f"{tf} break of structure ({v.structure['bos']}) at {v.structure.get('bos_level')}")
            if v.structure.get("choch") == ("bullish" if long else "bearish"):
                s_reasons.append(f"{tf} change of character ({v.structure['choch']})")
            if v.structure.get("sweep") == ("bullish" if long else "bearish"):
                s_reasons.append(f"{tf} liquidity sweep at {v.structure.get('sweep_level')}")
            if v.structure.get("trend") in ("uptrend", "downtrend"):
                s_reasons.append(f"{tf} structure: {v.structure['trend']}")
            if v.structure.get("consolidation"):
                s_warnings.append(f"{tf} is consolidating (range compression)")
    dom = views.get(agg.get("dominant_tf")) if agg.get("dominant_tf") else None
    if dom and dom.structure.get("available"):
        s_reasons.append(f"Support {dom.structure.get('support')} / resistance {dom.structure.get('resistance')}")
    components["market_structure"] = Evidence(
        available=bool(sw_sum),
        score=round(float(max(0.0, min(100.0, struct_score))), 1),
        reasons=s_reasons[:6] or ["No decisive structure edge"],
        warnings=s_warnings[:4],
        metrics={"by_timeframe": {tf: views[tf].structure.get("notes") for tf in views if views[tf].structure.get("available")}},
    )

    # ------------------------------------------------------------ technicals
    t_reasons: List[str] = []
    t_warnings: List[str] = []
    tw = 0.0
    tw_sum = 0.0
    for tf, v in views.items():
        if v.bars < MIN_BARS:
            continue
        w = settings.tf_weight(tf)
        tw_sum += w
        tw += w * _aligned(float(v.technicals.get("bias", 0.0)), direction)
    tech_score = tw / tw_sum if tw_sum else 50.0
    for tf in ("1h", "4h", "15m"):
        v = views.get(tf)
        if v and v.technicals.get("notes"):
            t_reasons.extend([f"{tf}: {n}" for n in v.technicals["notes"][:3]])
            t_warnings.extend([f"{tf}: {w}" for w in v.technicals.get("warnings", [])[:2]])
    components["technicals"] = Evidence(
        available=bool(tw_sum),
        score=round(float(max(0.0, min(100.0, tech_score))), 1),
        reasons=t_reasons[:6],
        warnings=t_warnings[:4],
        metrics={"by_timeframe": {tf: views[tf].technicals.get("bias") for tf in views}},
    )

    # ------------------------------------------------------------ derivatives
    deriv_ev = derivatives_evidence(derivatives or {}, direction)
    components["derivatives"] = Evidence(**deriv_ev)

    # ------------------------------------------------------------ multi timeframe
    agreement = float(agg.get("agreement") or 0.0)
    mt_score = agreement * 100.0
    mt_reasons: List[str] = []
    mt_warnings: List[str] = []
    if agg.get("supporting"):
        mt_reasons.append("Aligned: " + ", ".join(agg["supporting"]))
    if agg.get("opposing"):
        mt_reasons.append("Opposing: " + ", ".join(agg["opposing"]))
        mt_warnings.append("Timeframe disagreement reduces confidence")
    if "4h" in agg.get("supporting", []):
        mt_score += 8
    elif "4h" in agg.get("opposing", []):
        mt_score -= 15
        mt_warnings.append("4h timeframe opposes this direction")
    if "1h" in agg.get("supporting", []):
        mt_score += 5
    mt_score = max(0.0, min(100.0, mt_score))
    components["multi_timeframe"] = Evidence(
        available=True,
        score=round(mt_score, 1),
        reasons=mt_reasons or ["No timeframe alignment"],
        warnings=mt_warnings[:4],
        metrics={
            "agreement": agreement,
            "supporting": agg.get("supporting", []),
            "opposing": agg.get("opposing", []),
            "neutral": agg.get("neutral", []),
            "dominant_tf": agg.get("dominant_tf"),
            "tf_votes": agg.get("tf_votes", {}),
        },
    )

    # ------------------------------------------------------------ market regime
    reg_ev = regime_evidence(regime or {}, direction)
    components["market_regime"] = Evidence(**reg_ev)

    # ------------------------------------------------------------ data quality
    dq = 100.0
    dq_notes: List[str] = []
    dq_warnings: List[str] = []
    expected = list(settings.timeframes)
    missing = [tf for tf in expected if tf not in views or views[tf].bars < MIN_BARS]
    if missing:
        dq -= 15.0 * len(missing)
        dq_warnings.append("Missing timeframes: " + ", ".join(missing))
    for tf in ("1h", "4h"):
        v = views.get(tf)
        if v and 0 < v.bars < 200:
            dq -= 10.0
            dq_warnings.append(f"{tf} history is short ({v.bars} bars)")
    freshness_sec = None
    stale: List[str] = []
    for tf, v in views.items():
        if v.last_candle_ts:
            age = max(0.0, now - v.last_candle_ts / 1000.0)
            if freshness_sec is None or age < freshness_sec:
                freshness_sec = age
            if age > 2.5 * (TIMEFRAME_MS.get(tf, 60_000) / 1000.0) + 120:
                stale.append(tf)
    if stale:
        dq -= min(30.0, 10.0 * len(stale))
        dq_warnings.append("Stale candles: " + ", ".join(stale))
    unavail = sorted({u for v in views.values() for u in v.unavailable})
    if unavail:
        dq -= min(15.0, 3.0 * len(unavail))
        dq_warnings.append("Indicators unavailable: " + ", ".join(unavail[:6]))
    dq = max(0.0, min(100.0, dq))
    dq_reasons = [f"{len(expected) - len(missing)}/{len(expected)} timeframes present"]
    if freshness_sec is not None:
        dq_reasons.append(f"Most recent candle age {int(freshness_sec)}s")
    components["data_quality"] = Evidence(
        available=True,
        score=round(dq, 1),
        reasons=dq_reasons,
        warnings=dq_warnings[:4],
        metrics={"freshness_sec": int(freshness_sec) if freshness_sec is not None else None, "missing": missing},
    )
    return components
