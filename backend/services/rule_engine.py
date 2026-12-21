"""Configurable rule engine. Thresholds/weights live in backend/config.py (RULES)."""
from backend.config import RULES as DEFAULT_RULES


def evaluate_rules(tx, history_count=0, rules=None):
    """Check one validated transaction against every enabled rule.

    Args:
        tx: dict with type, amount, oldbalanceOrg, newbalanceOrig, step ...
        history_count: how many earlier transactions the same sender made in the rule window.
        rules: rule configuration (defaults to config.RULES).

    Returns:
        {"triggered": [{"id", "label", "weight", "detail"}...], "rule_score": 0..1}
    """
    rules = rules or DEFAULT_RULES
    triggered = []

    def hit(rule_id, detail):
        cfg = rules[rule_id]
        triggered.append({"id": rule_id, "label": cfg["label"], "weight": cfg["weight"], "detail": detail})

    amount = float(tx["amount"])
    old_org = float(tx["oldbalanceOrg"])
    new_org = float(tx["newbalanceOrig"])
    ttype = tx["type"]

    cfg = rules.get("large_amount", {})
    if cfg.get("enabled") and amount >= cfg["threshold"]:
        hit("large_amount", f"Amount {amount:,.2f} >= configured threshold {cfg['threshold']:,.0f}")

    cfg = rules.get("balance_depletion", {})
    if (cfg.get("enabled") and ttype in cfg["types"] and old_org >= cfg["min_amount"]
            and amount / old_org >= cfg["min_fraction"]):
        hit("balance_depletion", f"{amount / old_org:.0%} of the sender's balance was moved in one {ttype}")

    cfg = rules.get("insufficient_funds", {})
    if cfg.get("enabled") and ttype in cfg["types"] and amount > old_org + 1e-9:
        hit("insufficient_funds", f"Amount {amount:,.2f} is more than the sender's balance {old_org:,.2f}")

    cfg = rules.get("balance_inconsistency", {})
    if cfg.get("enabled"):
        expected = old_org + amount if ttype == "CASH_IN" else old_org - amount
        # If the sender lacks funds, insufficient_funds already covers it; avoid double counting.
        covered = ttype in rules["insufficient_funds"]["types"] and amount > old_org + 1e-9 \
            and rules["insufficient_funds"].get("enabled")
        if not covered and abs(expected - new_org) > cfg["tolerance"]:
            hit("balance_inconsistency",
                f"Expected new balance {expected:,.2f} but received {new_org:,.2f}")

    cfg = rules.get("rapid_repeat", {})
    if cfg.get("enabled") and history_count >= cfg["max_count"]:
        hit("rapid_repeat",
            f"{history_count} earlier transactions from this sender within {cfg['window_steps']} step(s)")

    rule_score = min(1.0, sum(t["weight"] for t in triggered))
    return {"triggered": triggered, "rule_score": round(rule_score, 4)}
