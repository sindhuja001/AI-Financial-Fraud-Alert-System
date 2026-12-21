from backend.config import RULES
from backend.services.rule_engine import evaluate_rules


def tx(**kw):
    base = {"step": 10, "type": "PAYMENT", "amount": 100.0, "oldbalanceOrg": 1000.0,
            "newbalanceOrig": 900.0, "oldbalanceDest": 0.0, "newbalanceDest": 0.0}
    base.update(kw)
    return base


def ids(result):
    return {t["id"] for t in result["triggered"]}


def test_normal_transaction_triggers_nothing():
    r = evaluate_rules(tx())
    assert r["triggered"] == [] and r["rule_score"] == 0


def test_large_amount_alone_is_weak():
    r = evaluate_rules(tx(amount=500_000, oldbalanceOrg=900_000, newbalanceOrig=400_000))
    assert ids(r) == {"large_amount"}
    assert r["rule_score"] < 0.5          # high amount alone is not proof of anything


def test_balance_depletion():
    r = evaluate_rules(tx(type="TRANSFER", amount=50_000, oldbalanceOrg=50_000, newbalanceOrig=0))
    assert "balance_depletion" in ids(r)


def test_depletion_ignores_payments_and_tiny_accounts():
    assert "balance_depletion" not in ids(evaluate_rules(tx(amount=50_000, oldbalanceOrg=50_000, newbalanceOrig=0)))
    assert "balance_depletion" not in ids(evaluate_rules(tx(type="TRANSFER", amount=50, oldbalanceOrg=50, newbalanceOrig=0)))


def test_insufficient_funds_does_not_double_count_inconsistency():
    r = evaluate_rules(tx(amount=5000, oldbalanceOrg=1000, newbalanceOrig=1000))
    assert ids(r) == {"insufficient_funds"}


def test_balance_inconsistency():
    r = evaluate_rules(tx(amount=100, oldbalanceOrg=1000, newbalanceOrig=500))
    assert ids(r) == {"balance_inconsistency"}


def test_cash_in_consistency():
    assert evaluate_rules(tx(type="CASH_IN", amount=100, oldbalanceOrg=1000, newbalanceOrig=1100))["triggered"] == []


def test_rapid_repeat_uses_history():
    assert "rapid_repeat" not in ids(evaluate_rules(tx(), history_count=2))
    assert "rapid_repeat" in ids(evaluate_rules(tx(), history_count=3))


def test_rules_are_configurable_and_scores_are_capped():
    custom = {k: dict(v) for k, v in RULES.items()}
    custom["large_amount"]["threshold"] = 50
    assert "large_amount" in ids(evaluate_rules(tx(), rules=custom))
    custom["large_amount"]["enabled"] = False
    assert "large_amount" not in ids(evaluate_rules(tx(), rules=custom))
    worst = evaluate_rules(tx(type="TRANSFER", amount=900_000, oldbalanceOrg=500_000, newbalanceOrig=7), history_count=9)
    assert worst["rule_score"] <= 1.0
