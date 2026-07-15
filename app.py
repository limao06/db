"""Flask application factory for Amazon BI Suite."""

import os
from hmac import compare_digest

from flask import Flask, Response, jsonify, request

from core.config import ensure_app_dirs
from routes import register_blueprints
from services.analysis_media_retention import cleanup_analysis_media


def create_app() -> Flask:
    ensure_app_dirs()
    cleanup_analysis_media()
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024

    auth_username = os.environ.get("APP_BASIC_AUTH_USERNAME", "")
    auth_password = os.environ.get("APP_BASIC_AUTH_PASSWORD", "")
    if auth_username or auth_password:
        if not auth_username or not auth_password:
            raise RuntimeError("APP_BASIC_AUTH_USERNAME and APP_BASIC_AUTH_PASSWORD must be set together")

        @app.before_request
        def require_basic_auth():
            if request.path == "/healthz":
                return None
            credentials = request.authorization
            if (
                credentials
                and compare_digest(credentials.username or "", auth_username)
                and compare_digest(credentials.password or "", auth_password)
            ):
                return None
            return Response(
                "Authentication required",
                status=401,
                headers={"WWW-Authenticate": 'Basic realm="Amazon BI Suite"'},
            )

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
