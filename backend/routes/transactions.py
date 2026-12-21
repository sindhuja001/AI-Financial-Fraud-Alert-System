"""GET /api/transactions, /api/transactions/<id>, /api/transactions/export"""
import csv
import io
import json

from flask import Blueprint, Response, jsonify, request

from backend.database import get_db
from backend.routes.auth import login_required
from backend.schemas import parse_pagination

bp = Blueprint("transactions", __name__, url_prefix="/api/transactions")

SORTABLE = {"created_at": "created_at", "amount": "amount", "risk_score": "risk_score",
            "type": "type", "fraud_probability": "fraud_probability", "id": "id"}


def row_to_dict(r):
    d = dict(r)
    d["rules_triggered"] = json.loads(d.get("rules_triggered") or "[]")
    d["predicted_fraud"] = bool(d["predicted_fraud"])
    d["anomaly_flag"] = bool(d["anomaly_flag"])
    return d


def _filters():
    where, params = [], []
    a = request.args
    if a.get("risk_level") in ("Low", "Medium", "High"):
        where.append("risk_level = ?"); params.append(a["risk_level"])
    if a.get("type"):
        where.append("type = ?"); params.append(a["type"].upper())
    if a.get("predicted_fraud") in ("0", "1"):
        where.append("predicted_fraud = ?"); params.append(int(a["predicted_fraud"]))
    if a.get("date_from"):
        where.append("date(created_at) >= date(?)"); params.append(a["date_from"])
    if a.get("date_to"):
        where.append("date(created_at) <= date(?)"); params.append(a["date_to"])
    q = (a.get("q") or "").strip()[:40]
    if q:
        like = f"%{q}%"
        where.append("(name_orig LIKE ? OR name_dest LIKE ? OR CAST(id AS TEXT) = ?)")
        params += [like, like, q]
    return (" WHERE " + " AND ".join(where)) if where else "", params


@bp.get("")
@login_required()
def list_transactions():
    page, per_page = parse_pagination(request.args)
    if page is None:
        return jsonify(error="page and per_page must be integers"), 400
    sort = SORTABLE.get(request.args.get("sort", "created_at"))
    if sort is None:
        return jsonify(error="Invalid sort column", allowed=list(SORTABLE)), 400
    order = "ASC" if request.args.get("order", "desc").lower() == "asc" else "DESC"
    where, params = _filters()
    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM transactions{where}", params).fetchone()[0]
    # `sort` and `order` come from fixed whitelists above, never from raw user text.
    rows = db.execute(
        f"SELECT * FROM transactions{where} ORDER BY {sort} {order}, id DESC LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page]).fetchall()
    return jsonify(items=[row_to_dict(r) for r in rows], page=page, per_page=per_page, total=total,
                   pages=max(1, -(-total // per_page)))


@bp.get("/<int:tx_id>")
@login_required()
def get_transaction(tx_id):
    db = get_db()
    row = db.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
    if row is None:
        return jsonify(error="Transaction not found"), 404
    alerts = db.execute("SELECT * FROM alerts WHERE transaction_id = ?", (tx_id,)).fetchall()
    return jsonify(transaction=row_to_dict(row), alerts=[dict(a) for a in alerts])


def _safe_cell(value):
    """Stop spreadsheet formula injection when the CSV is opened in Excel."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


@bp.get("/export")
@login_required()
def export_csv():
    where, params = _filters()
    rows = get_db().execute(
        f"SELECT * FROM transactions{where} ORDER BY id DESC LIMIT 50000", params).fetchall()
    buf = io.StringIO()
    cols = ["id", "created_at", "step", "type", "amount", "name_orig", "oldbalance_org", "newbalance_orig",
            "name_dest", "oldbalance_dest", "newbalance_dest", "fraud_probability", "predicted_fraud",
            "anomaly_flag", "anomaly_score", "risk_score", "risk_level", "rules"]
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        d = row_to_dict(r)
        d["rules"] = "; ".join(t["label"] for t in d["rules_triggered"])
        w.writerow([_safe_cell(d.get(c)) for c in cols])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=transactions.csv"})
