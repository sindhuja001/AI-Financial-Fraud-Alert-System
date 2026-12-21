"""Transparent 0-100 risk score. A PRIORITISATION score, not a calibrated probability of loss.

    score = 100 * ( p + (1 - p) * (anomaly_weight * a + rule_weight * r) )

p = classifier probability, a = anomaly score (0-1), r = rule score (0-1).
Anomaly and rule signals only use the headroom (1 - p) the model left open, so
correlated signals are not stacked on top of an already-high model score.
"""
from backend.config import SCORING as DEFAULT_SCORING


def _clamp(x):
    return max(0.0, min(1.0, float(x)))


def risk_level(score, scoring=None):
    scoring = scoring or DEFAULT_SCORING
    if score >= scoring["high_threshold"]:
        return "High"
    if score >= scoring["medium_threshold"]:
        return "Medium"
    return "Low"


def compute_risk(probability, anomaly_score, rule_score, scoring=None):
    scoring = scoring or DEFAULT_SCORING
    p, a, r = _clamp(probability), _clamp(anomaly_score), _clamp(rule_score)
    extra = scoring["anomaly_weight"] * a + scoring["rule_weight"] * r
    score = round(100 * (p + (1 - p) * min(1.0, extra)), 2)
    return {
        "risk_score": score,
        "risk_level": risk_level(score, scoring),
        "components": {
            "model_points": round(100 * p, 2),
            "anomaly_points": round(100 * (1 - p) * scoring["anomaly_weight"] * a, 2),
            "rule_points": round(100 * (1 - p) * scoring["rule_weight"] * r, 2),
        },
    }
