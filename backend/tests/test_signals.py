"""Signal generation, trade plan and lifecycle tests."""
import time

from hunter.analysis import aggregate_views
from hunter.config import Settings
from hunter.models import Evidence, TimeframeView
from hunter.scoring import compute_confidence, score_opportunity
from hunter.signals import (
    build_trade_plan,
    evaluate_signal,
    generate_signal,
    price_extended,
)


def _components(score=80.0, dq_score=None):
    dq_score = score if dq_score is None else dq_score
    comps = {}
    for key in ("volume_liquidity", "market_structure", "technicals", "derivatives",
                "multi_timeframe", "market_regime"):
        comps[key] = Evidence(score=score, available=True, reasons=[f"{key} strong"])
    comps["data_quality"] = Evidence(score=dq_score, available=True, reasons=["data ok"],
                                     metrics={"freshness_sec": 60, "missing": []})
    return comps


def _views(settings, signed=60.0, price=100.0, atr=2.0):
    views = {}
    now_ms = int(time.time() * 1000)
    bullish = signed > 0
    for tf in settings.timeframes:
        views[tf] = TimeframeView(
            timeframe=tf,
            bias="bullish" if bullish else ("bearish" if signed < 0 else "neutral"),
            strength=abs(signed),
            signed_score=signed,
            indicators={"atr": atr, "price": price},
            structure={
                "available": True,
                "trend": "uptrend" if bullish else "downtrend",
                "bos": "bullish" if bullish else "bearish",
                "support": price - 1.5,
                "resistance": price + 3.0,
                "last_swing_low": {"price": price - 2.5},
                "last_swing_high": {"price": price + 1.5},
                "consolidation": False,
            },
            volume={"available": True, "strength": 60.0, "bias": 40.0 if bullish else -40.0, "rvol": 2.1},
            technicals={"bias": 40.0 if bullish else -40.0, "notes": ["EMA stack aligned"]},
            bars=250,
            last_candle_ts=now_ms,
            price=price,
        )
    return views


def test_trade_plan_long_geometry():
    settings = Settings(db_path=":memory:")
    plan = build_trade_plan("LONG", 100.0, 2.0, {"support": 98.5, "last_swing_low": {"price": 97.0}}, settings)
    assert plan.entry_low < plan.entry_high <= 100.0
    assert plan.stop_loss < plan.entry_low
    assert plan.entry_mid < plan.tp1 < plan.tp2 < plan.tp3
    assert plan.risk_reward > 0
    assert plan.risk_pct > 0


def test_trade_plan_short_geometry():
    settings = Settings(db_path=":memory:")
    plan = build_trade_plan("SHORT", 100.0, 2.0, {"resistance": 101.5, "last_swing_high": {"price": 103.0}}, settings)
    assert plan.entry_high > plan.entry_low >= 100.0
    assert plan.stop_loss > plan.entry_high
    assert plan.tp3 < plan.tp2 < plan.tp1 < plan.entry_mid


def test_generate_signal_requires_thresholds():
    settings = Settings(db_path=":memory:", min_score=65.0, min_agreement=0.5)
    views = _views(settings)
    agg = aggregate_views(views, settings)
    comps = _components(80.0)
    breakdown = score_opportunity(comps, settings)
    confidence, _ = compute_confidence(breakdown, agg["agreement"], comps["data_quality"].score)
    signal = generate_signal("BTC/USDT", "binance", "spot", views, agg, comps, breakdown, confidence, settings=settings)
    assert signal is not None
    assert signal.direction == "LONG"
    assert signal.opportunity_score == 80.0
    assert signal.category == "Very Strong"
    assert signal.timeframes_supported
    assert signal.reasons_for_signal
    assert signal.reasons_signal_may_fail is not None
    assert signal.invalidation_conditions
    assert signal.holding_period
    assert signal.plan.stop_loss < signal.price
    assert signal.confidence == confidence

    # Below-threshold score must not produce a signal
    low_breakdown = score_opportunity(_components(55.0), settings)
    low = generate_signal("BTC/USDT", "binance", "spot", views, agg, _components(55.0),
                          low_breakdown, 50.0, settings=settings)
    assert low is None


def test_generate_signal_short_direction():
    settings = Settings(db_path=":memory:")
    views = _views(settings, signed=-60.0)
    agg = aggregate_views(views, settings)
    assert agg["direction"] == "SHORT"
    comps = _components(78.0)
    breakdown = score_opportunity(comps, settings)
    signal = generate_signal("ETH/USDT", "binance", "swap", views, agg, comps, breakdown, 70.0, settings=settings)
    assert signal is not None and signal.direction == "SHORT"
    assert signal.plan.stop_loss > signal.price
    assert signal.plan.tp1 < signal.price


def test_evaluate_signal_lifecycle():
    settings = Settings(db_path=":memory:")
    views = _views(settings)
    agg = aggregate_views(views, settings)
    comps = _components(80.0)
    breakdown = score_opportunity(comps, settings)
    signal = generate_signal("BTC/USDT", "binance", "spot", views, agg, comps, breakdown, 72.0, settings=settings)
    doc = signal.model_dump()
    plan = doc["plan"]

    at_entry = evaluate_signal(doc, plan["entry_mid"])
    assert "entry_reached" in at_entry["events"]
    assert at_entry["status"] == "ACTIVE"

    stopped = evaluate_signal(doc, plan["stop_loss"] - 0.01)
    assert stopped["status"] == "SL" and "sl_hit" in stopped["events"]

    tp1 = evaluate_signal(doc, plan["tp1"] + 0.01)
    assert tp1["status"] == "TP1" and "tp_hit" in tp1["events"]

    tp3 = evaluate_signal(doc, plan["tp3"] + 0.01)
    assert tp3["status"] == "TP3"

    invalid = evaluate_signal(doc, plan["entry_mid"], opposite_structure=True)
    assert invalid["status"] == "INVALIDATED" and "invalidated" in invalid["events"]

    # Closed signals and fully completed TP3 signals never change state.
    already_closed = {**doc, "status": "SL"}
    assert evaluate_signal(already_closed, plan["tp3"] * 1.1)["status"] == "SL"
    already_completed = {**doc, "status": "TP3"}
    assert evaluate_signal(already_completed, plan["stop_loss"])["status"] == "TP3"


def test_price_extended_guard():
    settings = Settings(db_path=":memory:")
    plan = build_trade_plan("LONG", 100.0, 2.0, {}, settings)
    assert price_extended(plan, plan.entry_high + plan.atr, "LONG") is True
    assert price_extended(plan, plan.entry_high, "LONG") is False
    short_plan = build_trade_plan("SHORT", 100.0, 2.0, {}, settings)
    assert price_extended(short_plan, short_plan.entry_low - short_plan.atr, "SHORT") is True
