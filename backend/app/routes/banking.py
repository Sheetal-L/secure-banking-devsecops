from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import or_
from werkzeug.security import generate_password_hash, check_password_hash
from ..errors import ApiError
from ..extensions import db, limiter
from ..models import Transaction
from ..security import current_user, clean_str, validate_password, log_event
from ..services import transactions as svc

accounts_bp = Blueprint("accounts", __name__, url_prefix="/api/accounts")
tx_bp = Blueprint("transactions", __name__, url_prefix="/api/transactions")
users_bp = Blueprint("users", __name__, url_prefix="/api/users")


def paginate(query):
    page = max(request.args.get("page", 1, type=int), 1)
    per = min(max(request.args.get("per_page", 10, type=int), 1), 100)
    return query.paginate(page=page, per_page=per, error_out=False), page, per


def apply_filters(q):
    a = request.args
    if a.get("type") in ("deposit", "withdraw", "transfer"):
        q = q.filter(Transaction.type == a["type"])
    if a.get("status") in ("completed", "failed"):
        q = q.filter(Transaction.status == a["status"])
    try:
        if a.get("date_from"):
            q = q.filter(Transaction.created_at >= datetime.fromisoformat(a["date_from"]))
        if a.get("date_to"):
            q = q.filter(Transaction.created_at < datetime.fromisoformat(a["date_to"]) + timedelta(days=1))
    except ValueError:
        raise ApiError("Invalid date filter")
    if a.get("q"):
        term = f"%{a['q'][:50]}%"  # bound parameter, no string concatenation into SQL
        q = q.filter(or_(Transaction.ref.ilike(term), Transaction.description.ilike(term)))
    return q.order_by(Transaction.created_at.desc(), Transaction.id.desc())


# ---- accounts ----
@accounts_bp.get("")
@accounts_bp.get("/me")
@jwt_required()
def my_account():
    return jsonify(current_user().account.to_dict())


@accounts_bp.get("/balance")
@jwt_required()
def balance():
    return jsonify(balance=str(current_user().account.balance))


# ---- transactions ----
def _do(fn, kind):
    user = current_user()
    d = request.get_json(silent=True) or {}
    desc = clean_str(d.get("description"), "Description", 200, required=False)
    key = clean_str(request.headers.get("Idempotency-Key") or d.get("idempotency_key"), "Idempotency key", 64, required=False)
    args = (user, d.get("to_account"), d.get("amount"), desc, key) if kind == "transfer" else (user, d.get("amount"), desc, key)
    try:
        t, replay = fn(*args)
    except ApiError as e:
        log_event(f"{kind}_rejected", user.id, e.message)
        raise
    log_event(f"{kind}_{'replayed' if replay else 'completed'}", user.id, t.ref)
    return jsonify(t.to_dict(user.account.id)), (200 if replay else 201)


@tx_bp.post("/deposit")
@jwt_required()
@limiter.limit("30 per minute")
def deposit():
    return _do(svc.deposit, "deposit")


@tx_bp.post("/withdraw")
@jwt_required()
@limiter.limit("30 per minute")
def withdraw():
    return _do(svc.withdraw, "withdraw")


@tx_bp.post("/transfer")
@jwt_required()
@limiter.limit("30 per minute")
def transfer():
    return _do(svc.transfer, "transfer")


@tx_bp.get("")
@jwt_required()
def history():
    acct = current_user().account
    q = Transaction.query.filter(or_(Transaction.sender_account_id == acct.id, Transaction.receiver_account_id == acct.id))
    p, page, per = paginate(apply_filters(q))
    return jsonify(items=[t.to_dict(acct.id) for t in p.items], page=page, per_page=per, total=p.total, pages=p.pages)


@tx_bp.get("/<int:tid>")
@jwt_required()
def detail(tid):
    acct = current_user().account
    t = db.session.get(Transaction, tid)
    if t is None or acct.id not in (t.sender_account_id, t.receiver_account_id):
        raise ApiError("Transaction not found", 404)  # 404 not 403: don't reveal existence (IDOR)
    return jsonify(t.to_dict(acct.id))


# ---- users ----
@users_bp.get("/me")
@jwt_required()
def profile():
    u = current_user()
    return jsonify(**u.to_dict(), account=u.account.to_dict(full=False))


@users_bp.put("/me")
@jwt_required()
def update_profile():
    u = current_user()
    u.full_name = clean_str((request.get_json(silent=True) or {}).get("full_name"), "Full name", 120)
    db.session.commit()
    return jsonify(u.to_dict())


@users_bp.put("/me/password")
@jwt_required()
@limiter.limit("5 per minute")
def change_password():
    u = current_user()
    d = request.get_json(silent=True) or {}
    if not isinstance(d.get("current_password"), str) or not check_password_hash(u.password_hash, d["current_password"]):
        log_event("password_change_failed", u.id)
        raise ApiError("Current password is incorrect", 403)
    validate_password(d.get("new_password"))
    u.password_hash = generate_password_hash(d["new_password"])
    db.session.commit()
    log_event("password_changed", u.id)
    return jsonify(message="Password updated")
