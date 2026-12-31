"""Data models shared across the engine, API and persistence layers."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iso_from_ms(ms: Optional[int]) -> Optional[str]:
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Evidence(BaseModel):
    """One scoring component. `score` is 0-100, `available=False` means excluded."""

    score: float = 0.0
    reasons: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    metrics: Dict[str, Any] = Field(default_factory=dict)
    available: bool = True


class TimeframeView(BaseModel):
    timeframe: str
    bias: str = "neutral"  # bullish | bearish | neutral
    strength: float = 0.0  # 0-100 absolute strength
    signed_score: float = 0.0  # -100..100 (negative = bearish)
    indicators: Dict[str, Any] = Field(default_factory=dict)
    structure: Dict[str, Any] = Field(default_factory=dict)
    volume: Dict[str, Any] = Field(default_factory=dict)
    technicals: Dict[str, Any] = Field(default_factory=dict)
    unavailable: List[str] = Field(default_factory=list)
    last_candle_ts: Optional[int] = None
    bars: int = 0
    price: Optional[float] = None


class ComponentScore(BaseModel):
    key: str
    label: str
    score: float
    weight: float
    weighted: float
    available: bool = True
    reasons: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class ScoreBreakdown(BaseModel):
    total: float
    category: str
    components: List[ComponentScore] = Field(default_factory=list)
    explanation: List[str] = Field(default_factory=list)
    weights_used: Dict[str, float] = Field(default_factory=dict)
    confidence: float = 0.0
    confidence_notes: List[str] = Field(default_factory=list)
    disclaimer: str = (
        "Opportunity score measures evidence strength only. It is NOT a win probability."
    )


class TradePlan(BaseModel):
    direction: str
    entry_low: float
    entry_high: float
    entry_mid: float
    stop_loss: float
    tp1: float
    tp2: float
    tp3: float
    risk_reward: float
    risk_pct: float
    atr: float
    rr_targets: List[float] = Field(default_factory=lambda: [1.5, 2.5, 4.0])


class SignalDocument(BaseModel):
    id: str
    created_at: str
    updated_at: Optional[str] = None
    symbol: str
    exchange: str
    market_type: str
    direction: str  # LONG | SHORT
    state: str  # EARLY | CONFIRMED | CONTINUATION | REVERSAL | INVALIDATED
    status: str = "ACTIVE"
    opportunity_score: float
    category: str
    confidence: float
    price: float
    plan: TradePlan
    holding_period: str
    timeframes_supported: List[str] = Field(default_factory=list)
    timeframe_bias: Dict[str, str] = Field(default_factory=dict)
    evidence: Dict[str, Evidence] = Field(default_factory=dict)
    score_breakdown: Optional[ScoreBreakdown] = None
    btc_condition: Dict[str, Any] = Field(default_factory=dict)
    data_freshness_sec: Optional[int] = None
    invalidation_conditions: List[str] = Field(default_factory=list)
    reasons_for_signal: List[str] = Field(default_factory=list)
    reasons_signal_may_fail: List[str] = Field(default_factory=list)
    news: Optional[Dict[str, Any]] = None
    news_items: List[Dict[str, Any]] = Field(default_factory=list)


class SignalSummary(BaseModel):
    id: str
    created_at: str
    symbol: str
    exchange: str
    market_type: str
    direction: str
    state: str
    status: str
    opportunity_score: float
    category: str
    confidence: float
    price: float
    entry_low: float
    entry_high: float
    stop_loss: float
    tp1: float
    tp2: float
    tp3: float
    risk_reward: float
    holding_period: str
    timeframes_supported: List[str] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: str
    version: str
    time: str
    database: str
    last_scan: Optional[Dict[str, Any]] = None
    exchanges_configured: List[str] = Field(default_factory=list)
    telegram_enabled: bool = False
    disclaimer: str = "Analysis only. Not financial advice. No automatic trading."


class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None
    time: str = Field(default_factory=utcnow_iso)
