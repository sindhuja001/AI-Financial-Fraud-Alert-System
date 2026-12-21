"""Request validation. Returns (clean_data, errors). Client-supplied predictions are ignored."""
import math
import re
from datetime import datetime

from backend.services.features import TX_TYPES

NAME_RE = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")
MAX_AMOUNT = 1e11
MONEY_FIELDS = ["amount", "oldbalanceOrg", "newbalanceOrig", "oldbalanceDest", "newbalanceDest"]


def _to_float(value, field, errors, minimum=0.0, allow_zero=True):
    if isinstance(value, bool) or value is None or value == "":
        errors[field] = "is required and must be a number"
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        errors[field] = "must be a number"
        return None
    if not math.isfinite(number):
        errors[field] = "must be a finite number"
    elif number < minimum or (number == minimum and not allow_zero):
        errors[field] = "must be greater than 0" if not allow_zero else "must not be negative"
    elif number > MAX_AMOUNT:
        errors[field] = "is unrealistically large"
    else:
        return number
    return None


def validate_transaction(data):
    """Validate one transaction dict. Unknown fields (e.g. isFraud, risk_score) are dropped."""
    errors = {}
    if not isinstance(data, dict):
        return None, {"body": "must be a JSON object"}
    clean = {}

    t = data.get("type")
    if not isinstance(t, str) or t.strip().upper() not in TX_TYPES:
        errors["type"] = "must be one of: " + ", ".join(TX_TYPES)
    else:
        clean["type"] = t.strip().upper()

    clean["amount"] = _to_float(data.get("amount"), "amount", errors, allow_zero=False)
    for field in MONEY_FIELDS[1:]:
        clean[field] = _to_float(data.get(field), field, errors)

    step = data.get("step")
    if step in (None, ""):
        clean["step"] = datetime.now().hour  # 1 step = 1 hour; default to current hour
    else:
        try:
            if isinstance(step, bool) or float(step) != int(float(step)):
                raise ValueError
            step = int(float(step))
            if step < 0 or step > 100000:
                raise ValueError
            clean["step"] = step
        except (TypeError, ValueError):
            errors["step"] = "must be a whole number between 0 and 100000"

    for field in ("nameOrig", "nameDest"):
        value = data.get(field)
        if value in (None, ""):
            clean[field] = None
        elif isinstance(value, str) and NAME_RE.match(value.strip()):
            clean[field] = value.strip()
        else:
            errors[field] = "may only contain letters, digits, _ and - (max 40 characters)"

    if errors:
        return None, errors
    return clean, {}


def validate_alert_update(data):
    if not isinstance(data, dict):
        return None, {"body": "must be a JSON object"}
    status = data.get("status")
    if status not in ("open", "reviewed", "false_positive"):
        return None, {"status": "must be one of: open, reviewed, false_positive"}
    return {"status": status}, {}


def parse_pagination(args, default_per_page=20, max_per_page=100):
    try:
        page = max(1, int(args.get("page", 1)))
        per_page = min(max_per_page, max(1, int(args.get("per_page", default_per_page))))
    except ValueError:
        return None, None
    return page, per_page
