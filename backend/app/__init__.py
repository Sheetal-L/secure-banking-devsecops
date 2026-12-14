import time
from decimal import Decimal
from flask import Flask, jsonify, request, g
from flask.json.provider import DefaultJSONProvider
from flask_cors import CORS
from prometheus_client import Counter, Histogram
from werkzeug.exceptions import HTTPException
from config import config_by_name
from .extensions import db, jwt, limiter, migrate
from .errors import ApiError

REQS = Counter("http_requests_total", "HTTP requests", ["method", "endpoint", "status"])
LAT = Histogram("http_request_duration_seconds", "Request latency", ["method", "endpoint"])


class Provider(DefaultJSONProvider):
    @staticmethod
    def default(o):
        if isinstance(o, Decimal):
            return str(o)
        return DefaultJSONProvider.default(o)


def create_app(env="development"):
    app = Flask(__name__)
    app.json = Provider(app)
    app.config.from_object(config_by_name[env]())
    db.init_app(app)
    jwt.init_app(app)
    limiter.init_app(app)
    migrate.init_app(app, db)
    CORS(app, origins=app.config["CORS_ORIGINS"], supports_credentials=False,
         allow_headers=["Content-Type", "Authorization", "Idempotency-Key"])

    from .models import RevokedToken
    from .security import log_event
    from .routes import register_blueprints
    register_blueprints(app)

    @jwt.token_in_blocklist_loader
    def revoked(_h, payload):
        return RevokedToken.query.filter_by(jti=payload["jti"]).first() is not None

    def _jwt_err(msg, event):
        def handler(*_a):
            log_event(event, None, request.path)
            return jsonify(error=msg), 401
        return handler
    jwt.unauthorized_loader(_jwt_err("Authentication required", "unauthorized_access"))
    jwt.invalid_token_loader(_jwt_err("Invalid token", "invalid_token"))
    jwt.expired_token_loader(_jwt_err("Token expired", "expired_token"))
    jwt.revoked_token_loader(_jwt_err("Token revoked", "revoked_token"))

    @app.errorhandler(ApiError)
    def api_err(e):
        return jsonify(error=e.message), e.status

    @app.errorhandler(HTTPException)
    def http_err(e):
        return jsonify(error=e.name), e.code

    @app.errorhandler(Exception)
    def unhandled(e):
        db.session.rollback()
        app.logger.exception("Unhandled error")  # stack trace to server log only
        return jsonify(error="Internal server error"), 500

    @app.before_request
    def _start():
        g.t0 = time.perf_counter()

    @app.after_request
    def _after(resp):
        ep = request.url_rule.rule if request.url_rule else "unmatched"
        if ep != "/metrics":
            REQS.labels(request.method, ep, resp.status_code).inc()
            LAT.labels(request.method, ep).observe(time.perf_counter() - g.get("t0", time.perf_counter()))
        resp.headers.update({
            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
            "Permissions-Policy": "geolocation=(), camera=(), microphone=()",
            "Cross-Origin-Resource-Policy": "same-origin"})
        if env == "production":
            resp.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return resp

    from .seed import register_cli
    register_cli(app)
    return app
