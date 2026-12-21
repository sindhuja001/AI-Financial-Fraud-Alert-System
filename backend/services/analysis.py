"""Glue: model + anomaly + rules -> one risk result per transaction."""
from backend.services.risk_scoring import compute_risk
from backend.services.rule_engine import evaluate_rules

DISCLAIMER = ("Prototype decision-support output. A high score means 'review this transaction', "
              "not 'this is fraud'. The score is not a calibrated probability of loss.")


def analyze_records(records, model_service, history_fn, rules, scoring):
    """Analyse validated transactions.

    history_fn(record) -> number of earlier transactions by the same sender in the rule window.
    """
    model_out = model_service.score(records)
    results = []
    for rec, m in zip(records, model_out):
        rule_res = evaluate_rules(rec, history_fn(rec), rules)
        risk = compute_risk(m["fraud_probability"], m["anomaly_score"], rule_res["rule_score"], scoring)
        level = risk["risk_level"]
        create_alert = level in ("Medium", "High") and (
            scoring["alert_min_level"] == "Medium" or level == "High")

        reasons = []
        if m["predicted_fraud"]:
            reasons.append(f"model probability {m['fraud_probability']:.2f}")
        if m["anomaly_flag"]:
            reasons.append("unusual pattern (anomaly detector)")
        reasons += [t["label"] for t in rule_res["triggered"]]
        alert_reason = f"{level} risk (score {risk['risk_score']:.0f}): " + (
            "; ".join(reasons) if reasons else "combined signals above threshold")

        results.append({
            **m,
            "rules_triggered": rule_res["triggered"],
            "rule_score": rule_res["rule_score"],
            **risk,
            "create_alert": create_alert,
            "alert_reason": alert_reason,
            "disclaimer": DISCLAIMER,
        })
    return results
