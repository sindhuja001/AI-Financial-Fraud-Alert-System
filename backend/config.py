"""Central configuration.

Everything you might want to tune lives here:
  * environment-based settings (load_config)
  * business RULES (thresholds / weights for the rule engine)
  * SCORING (how the final 0-100 risk score is built)
"""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
try:  # optional: read a local .env file if python-dotenv is installed
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass
FRONTEND_DIR = BASE_DIR / "frontend"

# --------------------------------------------------------------------------
# Rule engine configuration (edit here, nowhere else)
# --------------------------------------------------------------------------
# Each rule adds its "weight" (0-1) to the rule score; the sum is capped at 1.
# A high amount alone is only a weak signal (weight 0.2) and can never make
# a transaction High risk on its own.
DEBIT_TYPES = ["TRANSFER", "CASH_OUT", "PAYMENT", "DEBIT"]

RULES = {
    "large_amount": {
        "enabled": True,
        "label": "Unusually large amount",
        "threshold": 200_000,
        "weight": 0.20,
    },
    "balance_depletion": {
        "enabled": True,
        "label": "Sender balance (almost) fully drained",
        "min_fraction": 0.90,       # amount / old balance
        "min_amount": 10_000,       # ignore tiny accounts
        "types": ["TRANSFER", "CASH_OUT"],
        "weight": 0.35,
    },
    "insufficient_funds": {
        "enabled": True,
        "label": "Amount exceeds sender balance",
        "types": DEBIT_TYPES,
        "weight": 0.30,
    },
    "balance_inconsistency": {
        "enabled": True,
        "label": "Sender balances do not add up",
        "tolerance": 1.0,           # allowed rounding difference
        "weight": 0.25,
    },
    "rapid_repeat": {
        "enabled": True,
        "label": "Repeated transactions from the same sender in a short time",
        "window_steps": 2,          # 1 step = 1 hour in PaySim
        "max_count": 3,             # triggers when previous count >= max_count
        "weight": 0.25,
    },
}

# --------------------------------------------------------------------------
# Risk scoring configuration
# --------------------------------------------------------------------------
# score = 100 * ( p + (1 - p) * (anomaly_weight * a + rule_weight * r) )
#   p = classifier probability, a = anomaly score (0-1), r = rule score (0-1)
# Anomaly and rule signals only fill the "headroom" the model left, so a
# correlated signal is not simply added on top of an already-high model score.
SCORING = {
    "anomaly_weight": 0.25,
    "rule_weight": 0.35,
    "medium_threshold": 40,
    "high_threshold": 70,
    "alert_min_level": "Medium",   # Low transactions do not create alerts
}


def _flag(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def load_config(overrides=None):
    """Read settings from environment variables (see .env.example)."""
    env_name = os.getenv("APP_ENV", os.getenv("FLASK_ENV", "development")).lower()
    is_prod = env_name == "production"
    cfg = {
        "ENV_NAME": env_name,
        "IS_PRODUCTION": is_prod,
        "SECRET_KEY": os.getenv("SECRET_KEY") or ("" if is_prod else "dev-only-secret-change-me"),
        "DATABASE_PATH": os.getenv("DATABASE_PATH", str(BASE_DIR / "fraud_alerts.db")),
        "MODEL_DIR": os.getenv("MODEL_DIR", str(BASE_DIR / "models")),
        "FRONTEND_ORIGIN": os.getenv("FRONTEND_ORIGIN", "http://localhost:5500"),
        # Demo-user passwords. In production they MUST come from the environment;
        # if missing, a random one is generated and printed once to the log.
        "ADMIN_PASSWORD": os.getenv("ADMIN_PASSWORD") or ("" if is_prod else "Admin@12345"),
        "ANALYST_PASSWORD": os.getenv("ANALYST_PASSWORD") or ("" if is_prod else "Analyst@12345"),
        "VIEWER_PASSWORD": os.getenv("VIEWER_PASSWORD") or ("" if is_prod else "Viewer@12345"),
        "SEED_DEMO_DATA": _flag("SEED_DEMO_DATA", False),
        "MAX_CONTENT_LENGTH": 2 * 1024 * 1024,   # 2 MB upload limit
        "MAX_BATCH_ROWS": 5000,
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": _flag("COOKIE_SECURE", is_prod),
        "PERMANENT_SESSION_LIFETIME": 60 * 60 * 8,
        "RULES": RULES,
        "SCORING": SCORING,
        "TESTING": False,
    }
    if overrides:
        cfg.update(overrides)
    if not cfg["SECRET_KEY"]:
        # Random per-process key: sessions reset on restart. Set SECRET_KEY in production.
        cfg["SECRET_KEY"] = secrets.token_hex(32)
        print("[config] WARNING: SECRET_KEY not set; generated a temporary one.")
    return cfg
