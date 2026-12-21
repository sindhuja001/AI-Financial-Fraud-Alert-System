"""Flask application factory.

The same Flask app serves the JSON API (/api/...) and the static frontend, so a single
service can be deployed. During development you may also serve /frontend separately
(CORS is limited to FRONTEND_ORIGIN).
"""
import os

from flask import Flask, jsonify, redirect, request
from flask_cors import CORS

from backend.config import FRONTEND_DIR, load_config
from backend.database import close_db, get_db, init_db, seed_demo_transactions
from backend.routes import alerts, auth, dashboard, predictions, transactions
from backend.services.fraud_detection import ModelService


def create_app(overrides=None):
    cfg = load_config(overrides)
    app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
    app.config.update(cfg)

    CORS(app, resources={r"/api/*": {"origins": [cfg["FRONTEND_ORIGIN"]]}}, supports_credentials=True)

    init_db(app)
    app.teardown_appcontext(close_db)

    model_service = ModelService()
    model_service.load(cfg["MODEL_DIR"])
    app.extensions["model_service"] = model_service
    if not model_service.ready:
        print(f"[app] WARNING: {model_service.error}")

    if cfg["SEED_DEMO_DATA"]:
        try:
            n = seed_demo_transactions(app)
            if n:
                print(f"[app] Seeded {n} demo transactions")
        except Exception as exc:  # never block start-up because of demo data
            print(f"[app] Demo seeding skipped: {type(exc).__name__}: {exc}")

    for module in (auth, predictions, transactions, alerts, dashboard):
        app.register_blueprint(module.bp)

    @app.get("/api/health")
    def health():
        try:
            get_db().execute("SELECT 1")
            db_ok = True
        except Exception:
            db_ok = False
        ms = app.extensions["model_service"]
        body = {
            "status": "ok" if (db_ok and ms.ready) else "degraded",
            "database": "ok" if db_ok else "error",
            "model_loaded": ms.ready,
            "model": {"name": ms.meta.get("best_model"), "mode": ms.meta.get("mode"),
                      "trained_at": ms.meta.get("trained_at")} if ms.ready else None,
            "message": None if ms.ready else ms.error,
        }
        return jsonify(body), (200 if db_ok else 503)

    @app.get("/")
    def index():
        return redirect("/login.html")

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "font-src 'self' https://cdn.jsdelivr.net; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(404)
    def not_found(_e):
        return jsonify(error="Not found"), 404

    @app.errorhandler(405)
    def bad_method(_e):
        return jsonify(error="Method not allowed"), 405

    @app.errorhandler(413)
    def too_large(_e):
        return jsonify(error="Upload too large (max 2 MB)"), 413

    @app.errorhandler(500)
    def server_error(_e):
        return jsonify(error="Internal server error"), 500

    return app


if __name__ == "__main__":
    # Development server only. In production use gunicorn (see Dockerfile).
    application = create_app()
    application.run(host="127.0.0.1", port=int(os.getenv("PORT", 5000)),
                    debug=application.config["ENV_NAME"] == "development")
