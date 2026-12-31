"""Per-symbol analysis orchestration shared by the scanner and the API."""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import pandas as pd

from .analysis import MIN_BARS, aggregate_views, analyze_timeframe, build_components
from .config import Settings, get_settings
from .derivatives import analyze_derivatives
from .exchanges import TIMEFRAME_MS, ExchangeManager
from .indicators import compute_indicators
from .models import TimeframeView, utcnow_iso
from .regime import analyze_regime
from .scoring import compute_confidence, score_opportunity
from .signals import generate_signal
from .volume import cvd_from_trades


def fetch_multi_timeframe(
    manager: ExchangeManager,
    exchange: str,
    market_type: str,
    symbol: str,
    settings: Optional[Settings] = None,
    timeframes: Optional[List[str]] = None,
) -> Dict[str, pd.DataFrame]:
    settings = settings or get_settings()
    frames: Dict[str, pd.DataFrame] = {}
    for tf in timeframes or settings.timeframes:
        df = manager.fetch_ohlcv(exchange, market_type, symbol, tf, settings.ohlcv_limit)
        if df is not None and len(df) >= 30:
            frames[tf] = compute_indicators(df)
    return frames


def _pct_change(close: pd.Series, bars: int) -> Optional[float]:
    if len(close) <= bars:
        return None
    try:
        return float((close.iloc[-1] / close.iloc[-1 - bars] - 1.0) * 100.0)
    except (ZeroDivisionError, ValueError):
        return None


def build_regime(manager: ExchangeManager, settings: Optional[Settings] = None,
                 alt_1h: Optional[pd.DataFrame] = None) -> Dict[str, Any]:
    settings = settings or get_settings()
    btc = manager.fetch_btc_ohlcv("1h", settings.ohlcv_limit)
    if btc is not None:
        btc = compute_indicators(btc)
    return analyze_regime(btc, alt_1h)


def analyze_symbol(
    manager: ExchangeManager,
    exchange: str,
    market_type: str,
    symbol: str,
    settings: Optional[Settings] = None,
    regime: Optional[Dict[str, Any]] = None,
    collect_extras: bool = True,
    orderbook: Optional[Dict[str, Any]] = None,
    trades: Optional[List[Dict[str, Any]]] = None,
    news_items: Optional[List[Dict[str, Any]]] = None,
    created_at: Optional[str] = None,
) -> Dict[str, Any]:
    """Run full multi-timeframe analysis for one market and return a JSON-ready dict."""
    settings = settings or get_settings()
    created_at = created_at or utcnow_iso()
    frames = fetch_multi_timeframe(manager, exchange, market_type, symbol, settings)
    if not frames:
        return {
            "symbol": symbol,
            "exchange": exchange,
            "market_type": market_type,
            "generated_at": created_at,
            "error": "no_market_data",
        }

    views: Dict[str, TimeframeView] = {tf: analyze_timeframe(df, tf) for tf, df in frames.items()}
    agg = aggregate_views(views, settings)
    scoring_agg = dict(agg)
    if scoring_agg.get("direction") is None:
        scoring_agg["direction"] = "LONG"  # neutral fallback for scoring only; no signal can pass thresholds
        scoring_agg["neutral_fallback"] = True

    views_for_components = {tf: v for tf, v in views.items() if v.bars >= MIN_BARS}
    if not views_for_components:
        return {
            "symbol": symbol, "exchange": exchange, "market_type": market_type,
            "generated_at": created_at, "error": "insufficient_history",
        }

    if regime is None:
        regime = build_regime(manager, settings, frames.get("1h"))

    change_24h = _pct_change(frames.get("1h", next(iter(frames.values())))["close"], 24)
    change_4h = _pct_change(frames.get("1h", next(iter(frames.values())))["close"], 4)
    if market_type == "swap":
        derivatives = analyze_derivatives(manager, exchange, market_type, symbol)
        derivatives["price_change_24h_pct"] = change_24h
        derivatives["price_change_4h_pct"] = change_4h
    else:
        derivatives = {
            "available": False,
            "unavailable": ["not_a_derivatives_market"],
            "source": None,
            "open_interest": None,
            "oi_change_1h_pct": None,
            "oi_change_4h_pct": None,
            "funding_rate_pct": None,
            "long_short_ratio": None,
        }

    if collect_extras and not settings.skip_orderbook:
        if orderbook is None:
            orderbook = manager.fetch_order_book(exchange, market_type, symbol, limit=50)
        if trades is None:
            trades = manager.fetch_trades(exchange, market_type, symbol, limit=300)
    cvd = cvd_from_trades(trades) if trades else {"available": False, "unavailable": ["trades_missing"]}

    components = build_components(
        views_for_components,
        scoring_agg,
        derivatives=derivatives,
        regime=regime,
        orderbook=orderbook,
        cvd=cvd,
        settings=settings,
    )
    breakdown = score_opportunity(components, settings)
    dq = components.get("data_quality")
    dq_score = dq.score if dq is not None else 50.0
    freshness = (dq.metrics or {}).get("freshness_sec") if dq is not None else None
    fresh = freshness is not None and freshness <= 900
    confidence, conf_notes = compute_confidence(breakdown, float(agg.get("agreement", 0.0)), dq_score, fresh)
    breakdown.confidence = confidence
    breakdown.confidence_notes = conf_notes

    signal_doc = None
    if agg.get("direction") is not None:
        signal_doc = generate_signal(
            symbol=symbol,
            exchange=exchange,
            market_type=market_type,
            views=views_for_components,
            agg=agg,
            components=components,
            breakdown=breakdown,
            confidence=confidence,
            regime=regime,
            derivatives=derivatives,
            settings=settings,
            created_at=created_at,
            news_items=news_items,
        )

    plan_view = views_for_components.get(agg.get("plan_tf") or "") or next(iter(views_for_components.values()))
    result: Dict[str, Any] = {
        "symbol": symbol,
        "exchange": exchange,
        "market_type": market_type,
        "generated_at": created_at,
        "price": plan_view.price,
        "direction": agg.get("direction"),
        "score": breakdown.total,
        "category": breakdown.category,
        "confidence": confidence,
        "state": signal_doc.state if signal_doc else None,
        "score_breakdown": breakdown.model_dump(),
        "aggregation": agg,
        "timeframes": {tf: v.model_dump() for tf, v in views.items()},
        "derivatives": derivatives,
        "btc_regime": regime,
        "signal": signal_doc.model_dump() if signal_doc else None,
        "news": news_items or [],
        "data_freshness_sec": int(freshness) if freshness is not None else None,
        "thresholds": {"min_score": settings.min_score, "min_agreement": settings.min_agreement},
    }
    return result
