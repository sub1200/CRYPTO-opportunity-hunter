"""Opportunity scoring and confidence tests."""
from hunter.config import Settings, score_category
from hunter.models import Evidence
from hunter.scoring import compute_confidence, score_opportunity


def _components(score=75.0, dq_score=None):
    dq_score = score if dq_score is None else dq_score
    comps = {}
    for key in ("volume_liquidity", "market_structure", "technicals", "derivatives",
                "multi_timeframe", "market_regime"):
        comps[key] = Evidence(score=score, available=True, reasons=[f"{key} reason"])
    comps["data_quality"] = Evidence(score=dq_score, available=True, reasons=["data ok"],
                                     metrics={"freshness_sec": 60, "missing": []})
    return comps


def test_weighted_score_and_category():
    settings = Settings(db_path=":memory:")
    breakdown = score_opportunity(_components(75.0), settings)
    assert breakdown.total == 75.0
    assert breakdown.category == "Strong"
    assert abs(sum(breakdown.weights_used.values()) - 100.0) < 0.5


def test_unavailable_component_is_excluded_and_weights_renormalised():
    settings = Settings(db_path=":memory:")
    comps = _components(80.0)
    comps["derivatives"] = Evidence(score=0.0, available=False, warnings=["no derivatives data"])
    breakdown = score_opportunity(comps, settings)
    assert breakdown.total == 80.0
    assert breakdown.weights_used["derivatives"] == 0.0
    assert any("excluded" in line for line in breakdown.explanation)
    deriv = next(c for c in breakdown.components if c.key == "derivatives")
    assert deriv.available is False


def test_weights_are_configurable():
    settings = Settings(db_path=":memory:", weights={"volume_liquidity": 100.0, "market_structure": 0.0,
                                                      "technicals": 0.0, "derivatives": 0.0,
                                                      "multi_timeframe": 0.0, "market_regime": 0.0,
                                                      "data_quality": 0.0})
    comps = _components(50.0)
    comps["volume_liquidity"] = Evidence(score=90.0, available=True)
    breakdown = score_opportunity(comps, settings)
    assert breakdown.total == 90.0


def test_category_thresholds():
    assert score_category(95) == "Exceptional"
    assert score_category(85) == "Very Strong"
    assert score_category(72) == "Strong"
    assert score_category(61) == "Moderate"
    assert score_category(59) == "No actionable signal"


def test_confidence_is_bounded_and_separate_from_score():
    settings = Settings(db_path=":memory:")
    breakdown = score_opportunity(_components(90.0), settings)
    conf, notes = compute_confidence(breakdown, agreement=1.0, data_quality_score=100.0, fresh=True)
    assert 0.0 <= conf <= 95.0
    assert isinstance(notes, list)
    low_conf, low_notes = compute_confidence(breakdown, agreement=0.2, data_quality_score=40.0, fresh=False)
    assert low_conf < conf
    assert any("stale" in n.lower() for n in low_notes)


def test_disclaimer_explicitly_not_win_probability():
    settings = Settings(db_path=":memory:")
    breakdown = score_opportunity(_components(), settings)
    assert "not a win probability" in breakdown.disclaimer.lower()
