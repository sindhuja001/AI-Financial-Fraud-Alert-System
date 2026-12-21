"""Login / logout / current user, plus the login_required decorator."""
import time
from functools import wraps

from flask import Blueprint, current_app, jsonify, request, session
from werkzeug.security import check_password_hash

from backend.database import get_db

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

# Very small in-memory brute-force guard: 5 failures / 15 min per (ip, username)
_FAILS = {}
MAX_FAILS, WINDOW = 5, 15 * 60


def login_required(roles=None):
    """Decorator: user must be logged in (and have one of `roles` if given)."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return jsonify(error="Authentication required"), 401
            if roles and session.get("role") not in roles:
                return jsonify(error="You do not have permission for this action"), 403
            return fn(*args, **kwargs)
        return wrapper
    return deco


@bp.post("/login")
def login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="JSON body required"), 400
    username, password = data.get("username"), data.get("password")
    if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
        return jsonify(error="Username and password are required"), 400

    key = (request.remote_addr, username.lower())
    now = time.time()
    attempts = [t for t in _FAILS.get(key, []) if now - t < WINDOW]
    if len(attempts) >= MAX_FAILS and not current_app.config.get("TESTING"):
        return jsonify(error="Too many failed attempts. Try again later."), 429

    user = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if user is None or not check_password_hash(user["password_hash"], password):
        attempts.append(now)
        _FAILS[key] = attempts
        return jsonify(error="Invalid username or password"), 401

    _FAILS.pop(key, None)
    session.clear()
    session.permanent = True
    session["user_id"], session["username"], session["role"] = user["id"], user["username"], user["role"]
    return jsonify(user={"username": user["username"], "role": user["role"]})


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@bp.get("/me")
@login_required()
def me():
    return jsonify(user={"username": session["username"], "role": session["role"]})
