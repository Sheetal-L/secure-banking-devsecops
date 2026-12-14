from datetime import timedelta
from flask import Blueprint, jsonify, request
from sqlalchemy import func, or_
from ..errors import ApiError
from ..extensions import db
from ..models import User, Account, Transaction, SecurityLog, utcnow
from ..security import admin_required, current_user, log_event
from .banking import paginate, apply_filters

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


@bp.get("/dashboard")
@admin_required
def dashboard():
    vol = db.session.query(func.coalesce(func.sum(Transaction.amount), 0)).filter_by(status="completed").scalar()
    since = utcnow() - timedelta(days=7)
    events = dict(db.session.query(SecurityLog.event_type, func.count()).filter(SecurityLog.created_at >= since)
                  .group_by(SecurityLog.event_type).all())
    recent = Transaction.query.order_by(Transaction.created_at.desc()).limit(5).all()
    return jsonify(total_users=User.query.count(), total_accounts=Account.query.count(),
                   total_transactions=Transaction.query.count(), total_volume=str(vol),
                   recent_transactions=[t.to_dict() for t in recent], security_events_7d=events)


@bp.get("/users")
@admin_required
def users():
    q = User.query
    if request.args.get("q"):
        term = f"%{request.args['q'][:50]}%"
        q = q.filter(or_(User.email.ilike(term), User.full_name.ilike(term)))
    p, page, per = paginate(q.order_by(User.id))
    return jsonify(items=[{**u.to_dict(), "account": u.account.to_dict(full=False) if u.account else None} for u in p.items],
                   page=page, per_page=per, total=p.total, pages=p.pages)


@bp.get("/transactions")
@admin_required
def transactions():
    p, page, per = paginate(apply_filters(Transaction.query))
    return jsonify(items=[t.to_dict() for t in p.items], page=page, per_page=per, total=p.total, pages=p.pages)


@bp.get("/security-logs")
@admin_required
def security_logs():
    q = SecurityLog.query
    if request.args.get("event_type"):
        q = q.filter_by(event_type=request.args["event_type"][:40])
    p, page, per = paginate(q.order_by(SecurityLog.created_at.desc(), SecurityLog.id.desc()))
    return jsonify(items=[e.to_dict() for e in p.items], page=page, per_page=per, total=p.total, pages=p.pages)


@bp.put("/users/<int:uid>/status")
@admin_required
def set_status(uid):
    admin = current_user()
    flag = (request.get_json(silent=True) or {}).get("is_active")
    if not isinstance(flag, bool):
        raise ApiError("is_active must be boolean")
    target = db.session.get(User, uid)
    if target is None:
        raise ApiError("User not found", 404)
    if target.id == admin.id:
        raise ApiError("Admins cannot change their own status", 400)
    target.is_active = flag
    if target.account:
        target.account.status = "active" if flag else "frozen"
    db.session.commit()
    log_event("admin_user_status_change", admin.id, f"user {target.id} -> {'active' if flag else 'inactive'}")
    return jsonify(target.to_dict())
