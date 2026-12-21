import pytest

from backend.config import SCORING
from backend.services.risk_scoring import compute_risk, risk_level


def test_zero_signals_is_low():
    r = compute_risk(0, 0, 0)
    assert r["risk_score"] == 0 and r["risk_level"] == "Low"


def test_model_probability_dominates():
    assert compute_risk(0.95, 0, 0)["risk_level"] == "High"


def test_rules_and_anomaly_alone_cannot_reach_high():
    r = compute_risk(0, 1, 1)
    assert r["risk_score"] < SCORING["high_threshold"]


def test_no_double_counting_score_never_exceeds_100():
    assert compute_risk(1, 1, 1)["risk_score"] == 100
    assert compute_risk(0.9, 1, 1)["risk_score"] <= 100


def test_inputs_are_clamped():
    assert compute_risk(5, -3, 9)["risk_score"] <= 100


def test_components_add_up():
    r = compute_risk(0.3, 0.5, 0.5)
    assert sum(r["components"].values()) == pytest.approx(r["risk_score"], abs=0.05)


def test_thresholds_are_configurable():
    custom = {**SCORING, "medium_threshold": 10, "high_threshold": 20}
    assert risk_level(25, custom) == "High"
    assert risk_level(15, custom) == "Medium"
    assert risk_level(5, custom) == "Low"
