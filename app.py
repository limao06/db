"""Flask application factory for Amazon BI Suite."""

import os

from flask import Flask, jsonify

from core.config import ensure_app_dirs
from routes import register_blueprints
from services.analysis_media_retention import cleanup_analysis_media


def create_app() -> Flask:
    ensure_app_dirs()
    cleanup_analysis_media()
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024
    register_blueprints(app)
    return app


app = create_app()


@app.get("/healthz")
def health_check():
    """Unauthenticated liveness endpoint for the reverse proxy and Docker."""
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    debug = os.environ.get("FLASK_DEBUG", "").lower() in {"1", "true", "yes"}
    app.run(
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "5001")),
        debug=debug,
        threaded=True,
        use_reloader=debug,
    )
