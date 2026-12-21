"""GET /api/alerts, PATCH /api/alerts/<id>"""
from flask import Blueprint, jsonify, request, session

from backend.database import get_db, utcnow
from backend.routes.auth import login_required
from backend.routes.transactions import row_to_dict
from backend.schemas import parse_pagination, validate_alert_update

bp = Blueprint("alerts", __name__, url_prefix="/api/alerts")


@bp.get("")
@login_required()
def list_alerts():
    page, per_page = parse_pagination(request.args)
    if page is None:
        return jsonify(error="page and per_page must be integers"), 400
    where, params = [], []
    if request.args.get("severity") in ("Medium", "High"):
        where.append("a.severity = ?"); params.append(request.args["severity"])
    if request.args.get("status") in ("open", "reviewed", "false_positive"):
        where.append("a.status = ?"); params.append(request.args["status"])
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM alerts a{clause}", params).fetchone()[0]
    rows = db.execute(
        f"""SELECT a.*, t.type, t.amount, t.name_orig, t.name_dest, t.risk_score, t.fraud_probability
            FROM alerts a JOIN transactions t ON t.id = a.transaction_id{clause}
            ORDER BY CASE a.status WHEN 'open' THEN 0 ELSE 1 END, a.created_at DESC, a.id DESC
            LIMIT ? OFFSET ?""", params + [per_page, (page - 1) * per_page]).fetchall()
    return jsonify(items=[dict(r) for r in rows], page=page, per_page=per_page, total=total,
                   pages=max(1, -(-total // per_page)))


@bp.get("/<int:alert_id>")
@login_required()
def get_alert(alert_id):
    db = get_db()
    a = db.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
    if a is None:
        return jsonify(error="Alert not found"), 404
    t = db.execute("SELECT * FROM transactions WHERE id = ?", (a["transaction_id"],)).fetchone()
    return jsonify(alert=dict(a), transaction=row_to_dict(t))


@bp.patch("/<int:alert_id>")
@login_required(("admin", "analyst"))
def update_alert(alert_id):
    clean, errors = validate_alert_update(request.get_json(silent=True))
    if errors:
        return jsonify(error="Validation failed", fields=errors), 400
    db = get_db()
    if db.execute("SELECT 1 FROM alerts WHERE id = ?", (alert_id,)).fetchone() is None:
        return jsonify(error="Alert not found"), 404
    if clean["status"] == "open":
        db.execute("UPDATE alerts SET status='open', reviewed_by=NULL, reviewed_at=NULL WHERE id=?", (alert_id,))
    else:
        db.execute("UPDATE alerts SET status=?, reviewed_by=?, reviewed_at=? WHERE id=?",
                   (clean["status"], session["user_id"], utcnow(), alert_id))
    db.commit()
    row = db.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
    return jsonify(alert=dict(row))
