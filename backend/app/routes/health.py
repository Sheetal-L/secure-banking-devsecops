from flask import Blueprint, jsonify, Response
from sqlalchemy import text
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from ..extensions import db

bp = Blueprint("health", __name__)


@bp.get("/api/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify(status="ok", database="up")
    except Exception:
        return jsonify(status="degraded", database="down"), 503


@bp.get("/metrics")
def metrics():
    # Nginx must restrict this endpoint to the internal network (see nginx config, later stage).
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)
