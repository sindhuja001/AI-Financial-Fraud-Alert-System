# AI-Based Financial Fraud Alert System

A full-stack machine-learning application that analyzes financial transactions, detects anomalies, applies configurable fraud rules, and shows risk alerts in an interactive dashboard.

> **Educational prototype.** It flags transactions for **human review**. A prediction or high score does **not** prove fraud, and the system never blocks real transactions. It is not a production banking fraud-control system. Use synthetic or properly authorized data only.

## Features
- Classifier (Logistic Regression baseline, Random Forest, optional XGBoost) with class-imbalance handling and time-aware splitting
- Isolation Forest anomaly detector (anomaly ≠ fraud)
- Configurable rule engine (one file: `backend/config.py`)
- Transparent 0–100 risk score → Low / Medium / High, with alerts for Medium and High
- Flask REST API with validation, sessions, roles (admin / analyst / viewer), SQLite storage
- Dashboard, single and batch CSV analysis, history with filters, alert review, reports, CSV export
- Demo mode: runs without downloading any dataset

## Tech stack
Python · Pandas/NumPy · scikit-learn · Flask + Flask-CORS · SQLite · Joblib · HTML/CSS/JS · Bootstrap 5 · Chart.js · pytest · Docker/gunicorn.
SHAP and XGBoost are optional and **not** included by default (see Limitations).

## Architecture
```mermaid
flowchart LR
  B[Browser pages] -->|fetch JSON + session cookie| API[Flask API]
  API --> VAL[Validation]
  VAL --> CLF[Preprocessing + classifier]
  VAL --> ISO[Isolation Forest]
  VAL --> RUL[Rule engine]
  CLF --> SCORE[Risk scoring 0-100]
  ISO --> SCORE
  RUL --> SCORE
  SCORE --> DB[(SQLite: users, transactions, alerts)]
  DB --> API
  TRAIN[scripts/train_model.py] -->|Joblib| MODELS[models/]
  MODELS --> CLF
  MODELS --> ISO
```
Training (`scripts/`) is separate from the API (`backend/`). The API only loads saved models. The same Flask app also serves `frontend/`, so one service is enough for deployment.

## Folder structure
```text
backend/        app.py (factory) config.py database.py schemas.py wsgi
  routes/       auth predictions transactions alerts dashboard
  services/     features rule_engine risk_scoring anomaly_detection fraud_detection analysis
frontend/       login, dashboard, analyze, transactions, alerts, reports (+ assets/css, assets/js)
scripts/        train_model.py  demo_data.py  initialize_db.py
tests/          test_rules.py  test_risk_scoring.py  test_api.py  conftest.py
notebooks/      model_training.ipynb (not pre-executed)
Dockerfile  render.yaml  wsgi.py  requirements.txt  .env.example
```
Changes from the original plan: added `services/features.py` (shared training/API features), `services/analysis.py` (combines model + anomaly + rules), `scripts/demo_data.py`, `wsgi.py`, `frontend/assets/js/{login,reports}.js`, and deployment files.

## Dataset
Real mode uses the synthetic **PaySim** dataset: <https://www.kaggle.com/datasets/ealaxi/paysim1> (Kaggle login required; do not commit it).

**Features used:** `type`, `amount`, `oldbalanceOrg`, `newbalanceOrig`, `oldbalanceDest`, `newbalanceDest`, `hour` (= `step % 24`), plus engineered `errorBalanceOrig`, `errorBalanceDest`, `origEmptied`.
**Excluded:** `nameOrig`/`nameDest` (identifiers – the model would memorise accounts), `isFlaggedFraud` (output of the simulator's own rule → leakage), `isFraud` (target), raw `step` (grows with time, would not generalise).
**Splits:** by `step` (70 % train / 15 % validation / 15 % test), so training never sees the future. All fitting happens on the training split only. For very large files the majority class is subsampled **in training only** (`--max-train-rows`).

**Demo mode** (`--demo`) generates synthetic PaySim-style rows (`scripts/demo_data.py`). It is not real data, so its metrics say nothing about real-world performance.

## Risk score
```
score = 100 × ( p + (1 − p) × ( 0.25·a + 0.35·r ) )
p = classifier probability   a = anomaly score (0–1)   r = rule score (0–1, sum of triggered rule weights, capped at 1)
Low < 40 ≤ Medium < 70 ≤ High
```
Anomaly and rule signals only use the headroom the model left (1 − p), so correlated signals are not stacked on top of an already-high model score. Rules and anomaly alone cannot reach High. Weights and thresholds are in `SCORING` and `RULES` in `backend/config.py`. Tune thresholds on **validation** data: after training, `models/metadata.json` contains `risk_level_report_validation`. This is a prototype **prioritisation** score, not a calibrated probability of loss.

Rules: large amount (weak signal), sender balance drained, amount above balance, balances don't add up, repeated transactions from one sender in a short window (uses stored history).

## Results (demo data only)
Trained with `python scripts/train_model.py --demo` on 60,000 synthetic rows (1.5 % fraud). Best model chosen by validation PR-AUC; the threshold is chosen on validation, metrics are on the held-out test split.

| Model (test) | Precision | Recall | F1 | PR-AUC | ROC-AUC |
|---|---|---|---|---|---|
| Logistic Regression (selected, threshold 0.963) | 0.566 | 0.677 | 0.617 | 0.657 | 0.987 |
| Random Forest (threshold 0.5) | 0.476 | 0.630 | 0.542 | 0.547 | 0.979 |

These numbers describe **synthetic demo data only**. Re-train on PaySim to get PaySim numbers, and do not extrapolate either to real banking data.

## Run locally

**Windows PowerShell**
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
# optional real data: download PaySim CSV from Kaggle into the data\ folder
python scripts/train_model.py --demo                  # or: python scripts/train_model.py --data data\<file>.csv
python scripts/initialize_db.py --seed                # tables + users (+ demo transactions)
python -m backend.app                                 # http://127.0.0.1:5000
python -m pytest -q
```
**macOS / Linux:** `python3 -m venv venv && source venv/bin/activate`, then the same commands.

Open <http://127.0.0.1:5000>. **Local demo accounts (development only):** `admin / Admin@12345`, `analyst / Analyst@12345`, `viewer / Viewer@12345`. Viewers are read-only. Optional separate frontend server: set `window.API_BASE` in the pages, run `python -m http.server 5500` inside `frontend/`, and keep `FRONTEND_ORIGIN=http://localhost:5500`.

## Deploy
The app is one Docker service. The image trains the demo model during build. See `render.yaml`.

**Render (free tier):** push to GitHub → Render → *New → Blueprint* → select the repo → Apply. Render generates `SECRET_KEY` and the three passwords; read them under the service's *Environment* tab. Open the URL and log in as `admin`.
**Any Docker host:** `docker build -t fraud-alerts . && docker run -p 8000:8000 -e SECRET_KEY=... -e ADMIN_PASSWORD=... -e ANALYST_PASSWORD=... -e VIEWER_PASSWORD=... -e COOKIE_SECURE=false fraud-alerts` (the `COOKIE_SECURE=false` is only for plain-http local testing).

Notes: SQLite lives on the container disk, so on free hosts **data resets on redeploy/restart**; use a persistent disk (set `DATABASE_PATH`) for anything you want to keep. `SEED_DEMO_DATA=true` fills an empty DB with synthetic, fraud-enriched demo transactions – set it to `false` to start empty. Never run Flask debug mode in production (the Docker image uses gunicorn).

## API
All endpoints except `/api/auth/login` and `/api/health` need a login session cookie. Errors are JSON `{"error": "..."}` (400 validation, 401 not logged in, 403 role, 404, 413 too large, 503 model missing).

| Method & path | Purpose |
|---|---|
| `GET /api/health` | backend, database and model status (public) |
| `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` | session auth |
| `POST /api/predict` | analyse one transaction (admin, analyst) |
| `POST /api/predict/batch` | multipart CSV upload, field `file` (≤ 5,000 rows, 2 MB) |
| `GET /api/transactions` | `page, per_page, q, risk_level, type, predicted_fraud, date_from, date_to, sort, order` |
| `GET /api/transactions/<id>` · `GET /api/transactions/export` | detail · CSV export (same filters) |
| `GET /api/alerts` · `GET /api/alerts/<id>` | `severity, status, page, per_page` |
| `PATCH /api/alerts/<id>` | body `{"status": "open" \| "reviewed" \| "false_positive"}` (admin, analyst) |
| `GET /api/dashboard?days=30` | totals, risk distribution, daily/monthly trends, type breakdown, recent alerts |

Example:
```bash
curl -c jar -X POST localhost:5000/api/auth/login -H 'Content-Type: application/json' \
     -d '{"username":"analyst","password":"Analyst@12345"}'
curl -b jar -X POST localhost:5000/api/predict -H 'Content-Type: application/json' \
     -d '{"type":"TRANSFER","amount":450000,"oldbalanceOrg":450000,"newbalanceOrig":0,"oldbalanceDest":0,"newbalanceDest":0,"step":3,"nameOrig":"C100000042"}'
```
```json
{ "fraud_probability": 0.999, "predicted_fraud": true, "anomaly_flag": true, "anomaly_score": 1.0,
  "rule_score": 0.55, "risk_score": 100.0, "risk_level": "High",
  "rules_triggered": [{"id": "large_amount", "label": "Unusually large amount", "weight": 0.2, "detail": "..."},
                      {"id": "balance_depletion", "label": "Sender balance (almost) fully drained", "weight": 0.35, "detail": "..."}],
  "components": {"model_points": 99.9, "anomaly_points": 0.0, "rule_points": 0.0},
  "transaction_id": 1, "alert_id": 1, "disclaimer": "Prototype decision-support output..." }
```
Client-supplied `isFraud`, `risk_score` or probabilities are ignored; the server always computes them.

## Security notes
Passwords are hashed (Werkzeug); all SQL is parameterised; sort columns use whitelists; inputs are validated; HTML output is escaped; CSV exports neutralise formula injection; login is rate-limited; cookies are `HttpOnly`, `SameSite=Lax` (and `Secure` in production); a Content-Security-Policy is set; CORS is limited to `FRONTEND_ORIGIN`. Model files are Joblib pickles – only load files you trained yourself.

## Limitations and future work
- Trained on synthetic data; real fraud differs and drifts. Probabilities are not calibrated.
- Sender history for the "repeated transactions" rule only covers transactions analysed in this system.
- SQLite and an in-memory login limiter suit a single instance only; use PostgreSQL/Redis to scale.
- Not included yet: SHAP explanations, user management UI, password change, model monitoring/retraining, a real-time data feed.

## Repository details
**Description:** A full-stack machine learning application that analyzes financial transactions, detects anomalies, applies configurable fraud rules, and displays risk alerts through an interactive dashboard.
**Topics:** `machine-learning`, `fraud-detection`, `financial-analytics`, `python`, `flask`, `scikit-learn`, `isolation-forest`, `sqlite`, `javascript`, `bootstrap`

## Screenshots
_Add your own screenshots here after running the app (none are included)._

## License
MIT – see `LICENSE`. For learning purposes only.
