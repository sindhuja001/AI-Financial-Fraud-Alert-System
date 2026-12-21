"""GET /api/dashboard - summary numbers + chart data (also used by the Reports page)."""
from flask import Blueprint, jsonify, request

from backend.database import get_db
from backend.routes.auth import login_required

bp = Blueprint("dashboard", __name__, url_prefix="/api")


@bp.get("/dashboard")
@login_required()
def dashboard():
    try:
        days = min(365, max(1, int(request.args.get("days", 30))))
    except ValueError:
        return jsonify(error="days must be an integer"), 400
    db = get_db()
    one = lambda sql, p=(): db.execute(sql, p).fetchone()[0]
    window = f"-{days} days"

    totals = {
        "transactions": one("SELECT COUNT(*) FROM transactions"),
        "fraud_predictions": one("SELECT COUNT(*) FROM transactions WHERE predicted_fraud = 1"),
        "anomalies": one("SELECT COUNT(*) FROM transactions WHERE anomaly_flag = 1"),
        "alerts_total": one("SELECT COUNT(*) FROM alerts"),
        "alerts_open": one("SELECT COUNT(*) FROM alerts WHERE status = 'open'"),
        "total_amount": one("SELECT COALESCE(SUM(amount), 0) FROM transactions"),
    }
    risk = {"Low": 0, "Medium": 0, "High": 0}
    for r in db.execute("SELECT risk_level, COUNT(*) c FROM transactions GROUP BY risk_level"):
        risk[r["risk_level"]] = r["c"]

    daily = [dict(r) for r in db.execute(
        """SELECT date(created_at) AS day, COUNT(*) AS transactions,
                  SUM(risk_level = 'High') AS high, SUM(risk_level = 'Medium') AS medium
           FROM transactions WHERE date(created_at) >= date('now', ?)
           GROUP BY day ORDER BY day""", (window,))]
    monthly = [dict(r) for r in db.execute(
        """SELECT strftime('%Y-%m', created_at) AS month, COUNT(*) AS transactions,
                  SUM(risk_level = 'High') AS high, SUM(risk_level = 'Medium') AS medium
           FROM transactions GROUP BY month ORDER BY month""")]
    by_type = [dict(r) for r in db.execute(
        """SELECT type, COUNT(*) AS transactions, SUM(risk_level = 'High') AS high,
                  SUM(risk_level = 'Medium') AS medium, ROUND(SUM(amount), 2) AS total_amount
           FROM transactions GROUP BY type ORDER BY transactions DESC""")]
    recent = [dict(r) for r in db.execute(
        """SELECT a.id, a.severity, a.status, a.reason, a.created_at, t.type, t.amount, t.risk_score
           FROM alerts a JOIN transactions t ON t.id = a.transaction_id
           ORDER BY a.created_at DESC, a.id DESC LIMIT 6""")]
    return jsonify(totals=totals, risk_distribution=risk, daily=daily, monthly=monthly,
                   by_type=by_type, recent_alerts=recent, days=days)
