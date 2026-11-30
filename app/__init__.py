"""Flask application factory."""

from flask import Flask, jsonify


def create_app(test_config=None):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    if test_config:
        app.config.update(test_config)

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "application": "Battery Passport Ledger"})

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    return app
