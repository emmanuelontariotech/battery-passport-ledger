"""Flask application factory and browser security headers."""

from pathlib import Path

from flask import Flask, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from .errors import PassportError
from .services import MAX_DOCUMENT_BYTES, PassportService


def create_app(test_config=None):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config.from_mapping(
        DATA_DIR=str(Path(app.root_path).parent / "data"),
        SEED_DEMO=True,
        MAX_CONTENT_LENGTH=MAX_DOCUMENT_BYTES + 64 * 1024,
    )
    if test_config:
        app.config.update(test_config)

    app.extensions["passport_service"] = PassportService(
        app.config["DATA_DIR"], seed_demo=app.config["SEED_DEMO"]
    )

    from .api import api

    app.register_blueprint(api)

    @app.get("/api/health")
    def health():
        status = app.extensions["passport_service"].chain_status()
        return jsonify(
            {
                "status": "ok" if status["valid"] else "degraded",
                "application": "Battery Passport Ledger",
                "chain_valid": status["valid"],
                "blocks": status["block_count"],
            }
        )

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.errorhandler(PassportError)
    def handle_passport_error(error):
        return (
            jsonify({"error": error.message, "code": error.code}),
            error.status_code,
        )

    @app.errorhandler(RequestEntityTooLarge)
    def handle_large_upload(_error):
        return (
            jsonify(
                {
                    "error": "The request is too large. Evidence documents are limited to 2 MB.",
                    "code": "DOCUMENT_TOO_LARGE",
                }
            ),
            413,
        )

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.path == "/" or request.path.startswith("/static/"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                "script-src 'self'; connect-src 'self'; font-src 'self'; "
                "object-src 'none'; base-uri 'self'; form-action 'self'"
            )
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
