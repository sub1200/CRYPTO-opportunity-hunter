"""Transparent opportunity scoring (0-100) and model confidence.

The score is a weighted average of evidence components. Weights are configurable
(env/config file). The score is NEVER described as a win probability.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .config import Settings, get_settings, score_category
from .models import ComponentScore, Evidence, ScoreBreakdown

COMPONENT_LABELS = {
    "volume_liquidity": "Volume & liquidity",
    "market_structure": "Market structure",
    "technicals": "Technical indicators",
    "derivatives": "Derivatives positioning",
    "multi_timeframe": "Multi-timeframe confirmation",
    "market_regime": "Market regime",
    "data_quality": "Data quality",
}


def score_opportunity(
    components: Dict[str, Evidence],
    settings: Optional[Settings] = None,
) -> ScoreBreakdown:
    settings = settings or get_settings()
    comp_scores: List[ComponentScore] = []
    available_weight = 0.0
    weighted_sum = 0.0
    for key in COMPONENT_LABELS:
        ev = components.get(key)
        if ev is None:
            ev = Evidence(score=0.0, available=False, warnings=["component missing"])
        weight = settings.weight(key)
        if ev.available:
            available_weight += weight
            weighted_sum += weight * max(0.0, min(100.0, float(ev.score)))
        comp_scores.append(
            ComponentScore(
                key=key,
                label=COMPONENT_LABELS[key],
                score=round(float(ev.score), 1),
                weight=weight,
                weighted=0.0,
                available=ev.available,
                reasons=list(ev.reasons)[:8],
                warnings=list(ev.warnings)[:6],
            )
        )

    total = 0.0
    weights_used: Dict[str, float] = {}
    if available_weight > 0:
        total = weighted_sum / available_weight
    for cs in comp_scores:
        if cs.available and available_weight > 0:
            cs.weighted = round(cs.score * (cs.weight / available_weight), 2)
            weights_used[cs.key] = round(cs.weight / available_weight * 100.0, 1)
        else:
            weights_used[cs.key] = 0.0
    total = round(max(0.0, min(100.0, total)), 1)

    explanation: List[str] = []
    for cs in comp_scores:
        if not cs.available:
            explanation.append(f"{cs.label}: excluded (data unavailable) — weights renormalised")
            continue
        top_reason = cs.reasons[0] if cs.reasons else "no strong signal"
        explanation.append(f"{cs.label}: {cs.score:.0f}/100 (weight {weights_used.get(cs.key, 0):.0f}%) — {top_reason}")
    for cs in comp_scores:
        for w in cs.warnings[:2]:
            explanation.append(f"Risk note ({cs.label}): {w}")

    return ScoreBreakdown(
        total=total,
        category=score_category(total),
        components=comp_scores,
        explanation=explanation,
        weights_used=weights_used,
        confidence=0.0,
    )


def compute_confidence(
    breakdown: ScoreBreakdown,
    agreement: float,
    data_quality_score: float,
    fresh: bool = True,
) -> Tuple[float, List[str]]:
    """Model confidence (0-95) is separate from the opportunity score."""
    scores = [c.score for c in breakdown.components if c.available]
    if len(scores) > 1:
        mean = sum(scores) / len(scores)
        variance = sum((s - mean) ** 2 for s in scores) / len(scores)
        dispersion = math.sqrt(variance)
    else:
        dispersion = 25.0
    consistency = max(0.0, 100.0 - dispersion * 1.2)
    notes: List[str] = []
    conf = 0.40 * max(0.0, min(100.0, data_quality_score)) + 0.35 * max(0.0, min(1.0, agreement)) * 100.0 + 0.25 * consistency
    if not fresh:
        conf -= 10
        notes.append("Data is stale — confidence reduced")
    missing_components = [c.label for c in breakdown.components if not c.available]
    if missing_components:
        notes.append("Unavailable inputs: " + ", ".join(missing_components))
    conf = max(0.0, min(95.0, conf))
    return round(conf, 1), notes
