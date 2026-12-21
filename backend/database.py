"""SQLite access. All SQL uses parameters (?) - never string formatting of user input."""
import json
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin','analyst','viewer')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    step INTEGER NOT NULL,
    type TEXT NOT NULL,
    amount REAL NOT NULL,
    name_orig TEXT,
    oldbalance_org REAL NOT NULL,
    newbalance_orig REAL NOT NULL,
    name_dest TEXT,
    oldbalance_dest REAL NOT NULL,
    newbalance_dest REAL NOT NULL,
    fraud_probability REAL NOT NULL,
    predicted_fraud INTEGER NOT NULL,
    anomaly_flag INTEGER NOT NULL,
    anomaly_score REAL NOT NULL,
    rules_triggered TEXT NOT NULL DEFAULT '[]',
    risk_score REAL NOT NULL,
    risk_level TEXT NOT NULL CHECK (risk_level IN ('Low','Medium','High')),
    created_at TEXT NOT NULL,
    created_by INTEGER REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_tx_created ON transactions(created_at);
CREATE INDEX IF NOT EXISTS idx_tx_level ON transactions(risk_level);
CREATE INDEX IF NOT EXISTS idx_tx_orig ON transactions(name_orig, step);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('Medium','High')),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','reviewed','false_positive')),
    created_at TEXT NOT NULL,
    reviewed_by INTEGER REFERENCES users(id),
    reviewed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_alert_status ON alerts(status, severity);
"""


def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def connect(path):
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def get_db():
    """One connection per request, closed automatically."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE_PATH"])
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app):
    """Create tables and make sure the three demo users exist."""
    conn = connect(app.config["DATABASE_PATH"])
    try:
        conn.executescript(SCHEMA)
        for username, role, key in (
            ("admin", "admin", "ADMIN_PASSWORD"),
            ("analyst", "analyst", "ANALYST_PASSWORD"),
            ("viewer", "viewer", "VIEWER_PASSWORD"),
        ):
            exists = conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
            if exists:
                continue
            password = app.config.get(key) or secrets.token_urlsafe(12)
            if not app.config.get(key):
                print(f"[init_db] Generated password for '{username}': {password}  (set {key} to choose your own)")
            conn.execute(
                "INSERT INTO users (username, password_hash, role, created_at) VALUES (?,?,?,?)",
                (username, generate_password_hash(password), role, utcnow()),
            )
        conn.commit()
    finally:
        conn.close()


def insert_transaction(db, tx, result, user_id=None, created_at=None):
    """Store one analysed transaction (and its alert if risk is high enough).

    Returns (transaction_id, alert_id or None).
    """
    cur = db.execute(
        """INSERT INTO transactions
           (step, type, amount, name_orig, oldbalance_org, newbalance_orig, name_dest,
            oldbalance_dest, newbalance_dest, fraud_probability, predicted_fraud,
            anomaly_flag, anomaly_score, rules_triggered, risk_score, risk_level,
            created_at, created_by)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            tx["step"], tx["type"], tx["amount"], tx.get("nameOrig"), tx["oldbalanceOrg"],
            tx["newbalanceOrig"], tx.get("nameDest"), tx["oldbalanceDest"], tx["newbalanceDest"],
            result["fraud_probability"], int(result["predicted_fraud"]), int(result["anomaly_flag"]),
            result["anomaly_score"], json.dumps(result["rules_triggered"]), result["risk_score"],
            result["risk_level"], created_at or utcnow(), user_id,
        ),
    )
    tx_id = cur.lastrowid
    alert_id = None
    if result.get("create_alert"):
        c2 = db.execute(
            "INSERT INTO alerts (transaction_id, reason, severity, status, created_at) VALUES (?,?,?,?,?)",
            (tx_id, result["alert_reason"], result["risk_level"], "open", created_at or utcnow()),
        )
        alert_id = c2.lastrowid
    return tx_id, alert_id


def count_recent_by_sender(db, name_orig, step, window_steps):
    """How many already-stored transactions has this sender made in the last N steps?"""
    if not name_orig:
        return 0
    row = db.execute(
        "SELECT COUNT(*) AS c FROM transactions WHERE name_orig = ? AND step BETWEEN ? AND ?",
        (name_orig, step - window_steps, step),
    ).fetchone()
    return row["c"]


def seed_demo_transactions(app, n=250):
    """Fill an empty database with analysed demo transactions so dashboards are not empty.

    Uses the real scoring pipeline on synthetic data. Only runs when SEED_DEMO_DATA is on
    and the transactions table is empty.
    """
    import pandas as pd
    from scripts.demo_data import generate_demo_transactions
    from backend.services.analysis import analyze_records
    import random

    model_service = app.extensions["model_service"]
    if not model_service.ready:
        return 0
    conn = connect(app.config["DATABASE_PATH"])
    try:
        if conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] > 0:
            return 0
        df = generate_demo_transactions(n=6000, fraud_rate=0.03, seed=7)
        fraud = df[df.isFraud == 1].head(n // 5)
        normal = df[df.isFraud == 0].head(n - len(fraud))
        sample = pd.concat([fraud, normal])
        sample = sample.sample(frac=1, random_state=3).reset_index(drop=True)
        records = []
        for _, r in sample.iterrows():
            records.append({
                "step": int(r.step) % 720, "type": r.type, "amount": float(r.amount),
                "nameOrig": r.nameOrig, "oldbalanceOrg": float(r.oldbalanceOrg),
                "newbalanceOrig": float(r.newbalanceOrig), "nameDest": r.nameDest,
                "oldbalanceDest": float(r.oldbalanceDest), "newbalanceDest": float(r.newbalanceDest),
            })
        results = analyze_records(records, model_service, lambda rec: 0,
                                  app.config["RULES"], app.config["SCORING"])
        rng = random.Random(11)
        now = datetime.now(timezone.utc)
        admin = conn.execute("SELECT id FROM users WHERE username='admin'").fetchone()
        for rec, res in zip(records, results):
            when = now - timedelta(days=rng.randint(0, 59), hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
            _, alert_id = insert_transaction(conn, rec, res, admin["id"] if admin else None,
                                             when.strftime("%Y-%m-%d %H:%M:%S"))
            if alert_id and rng.random() < 0.35:
                conn.execute("UPDATE alerts SET status='reviewed', reviewed_at=?, reviewed_by=? WHERE id=?",
                             (when.strftime("%Y-%m-%d %H:%M:%S"), admin["id"] if admin else None, alert_id))
        conn.commit()
        return len(records)
    finally:
        conn.close()
