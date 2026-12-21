"""POST /api/predict and POST /api/predict/batch"""
import csv
import io

from flask import Blueprint, current_app, jsonify, request, session

from backend.database import count_recent_by_sender, get_db, insert_transaction
from backend.routes.auth import login_required
from backend.schemas import validate_transaction
from backend.services.analysis import analyze_records

bp = Blueprint("predictions", __name__, url_prefix="/api")

WRITE_ROLES = ("admin", "analyst")
CSV_ALIASES = {"oldbalanceorg": "oldbalanceOrg", "newbalanceorig": "newbalanceOrig",
               "oldbalancedest": "oldbalanceDest", "newbalancedest": "newbalanceDest",
               "nameorig": "nameOrig", "namedest": "nameDest", "step": "step", "type": "type",
               "amount": "amount"}


def _history_fn(db, rules):
    window = rules["rapid_repeat"]["window_steps"]
    return lambda rec: count_recent_by_sender(db, rec.get("nameOrig"), rec["step"], window)


def _model_or_503():
    svc = current_app.extensions["model_service"]
    if not svc.ready:
        return None, (jsonify(error="Model not available", detail=svc.error), 503)
    return svc, None


def _public(rec, res, tx_id=None, alert_id=None):
    """What the client sees (no internal flags)."""
    out = {k: res[k] for k in (
        "fraud_probability", "predicted_fraud", "anomaly_flag", "anomaly_score", "rules_triggered",
        "rule_score", "risk_score", "risk_level", "components", "disclaimer")}
    out.update(transaction_id=tx_id, alert_id=alert_id, transaction=rec)
    return out


@bp.post("/predict")
@login_required(WRITE_ROLES)
def predict():
    data = request.get_json(silent=True)
    clean, errors = validate_transaction(data)
    if errors:
        return jsonify(error="Validation failed", fields=errors), 400
    svc, err = _model_or_503()
    if err:
        return err
    db, cfg = get_db(), current_app.config
    res = analyze_records([clean], svc, _history_fn(db, cfg["RULES"]), cfg["RULES"], cfg["SCORING"])[0]
    tx_id, alert_id = insert_transaction(db, clean, res, session["user_id"])
    db.commit()
    return jsonify(_public(clean, res, tx_id, alert_id)), 201


@bp.post("/predict/batch")
@login_required(WRITE_ROLES)
def predict_batch():
    file = request.files.get("file")
    if file is None or not file.filename.lower().endswith(".csv"):
        return jsonify(error="Upload a .csv file in the 'file' form field"), 400
    svc, err = _model_or_503()
    if err:
        return err
    try:
        text = file.stream.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        return jsonify(error="CSV must be UTF-8 encoded"), 400

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return jsonify(error="CSV is empty"), 400
    mapping = {h: CSV_ALIASES.get(h.strip().lower()) for h in reader.fieldnames}
    needed = {"type", "amount", "oldbalanceOrg", "newbalanceOrig", "oldbalanceDest", "newbalanceDest"}
    missing = needed - set(mapping.values())
    if missing:
        return jsonify(error="CSV is missing required columns", missing=sorted(missing)), 400

    max_rows = current_app.config["MAX_BATCH_ROWS"]
    valid, row_numbers, row_errors = [], [], []
    for i, raw in enumerate(reader, start=2):          # row 1 is the header
        if len(valid) + len(row_errors) >= max_rows:
            return jsonify(error=f"Too many rows (max {max_rows})"), 413
        row = {mapping[k]: v for k, v in raw.items() if k in mapping and mapping[k]}
        clean, errors = validate_transaction(row)
        if errors:
            if len(row_errors) < 50:
                row_errors.append({"row": i, "errors": errors})
            else:
                row_errors.append(None)
        else:
            valid.append(clean)
            row_numbers.append(i)
    n_invalid = len(row_errors)
    row_errors = [e for e in row_errors if e]
    if not valid:
        return jsonify(error="No valid rows found", row_errors=row_errors[:50]), 400

    db, cfg = get_db(), current_app.config
    # The model call is vectorised; history counts are read as rows are stored.
    results = analyze_records(valid, svc, _history_fn(db, cfg["RULES"]), cfg["RULES"], cfg["SCORING"])
    summary = {"Low": 0, "Medium": 0, "High": 0}
    preview = []
    for n, (rec, res) in zip(row_numbers, zip(valid, results)):
        tx_id, alert_id = insert_transaction(db, rec, res, session["user_id"])
        summary[res["risk_level"]] += 1
        if len(preview) < 200:
            preview.append({"row": n, "transaction_id": tx_id, "alert_id": alert_id, "type": rec["type"],
                            "amount": rec["amount"], "risk_score": res["risk_score"],
                            "risk_level": res["risk_level"],
                            "rules": [t["label"] for t in res["rules_triggered"]]})
    db.commit()
    return jsonify(analyzed=len(valid), invalid_rows=n_invalid, risk_summary=summary,
                   row_errors=row_errors[:50], results=preview), 201
