from decimal import Decimal
from flask import Blueprint, jsonify, request, current_app
from flask_jwt_extended import create_access_token, jwt_required, get_jwt
from werkzeug.security import generate_password_hash, check_password_hash
from ..errors import ApiError
from ..extensions import db, limiter
from ..models import User, Account, RevokedToken, utcnow
from ..security import validate_password, clean_str, log_event, current_user, EMAIL_RE
from datetime import timedelta

bp = Blueprint("auth", __name__, url_prefix="/api/auth")
_DUMMY = generate_password_hash("not-a-real-password")  # equalises timing for unknown emails


@bp.post("/register")
@limiter.limit("10 per hour")
def register():
    d = request.get_json(silent=True) or {}
    name = clean_str(d.get("full_name"), "Full name", 120)
    email = clean_str(d.get("email"), "Email", 255).lower()
    if not EMAIL_RE.match(email):
        raise ApiError("Invalid email")
    validate_password(d.get("password"))
    if d.get("password") != d.get("confirm_password"):
        raise ApiError("Passwords do not match")
    if User.query.filter_by(email=email).first():
        raise ApiError("Registration failed: email unavailable", 409)
    user = User(full_name=name, email=email, role="user", password_hash=generate_password_hash(d["password"]))
    db.session.add(user)
    db.session.flush()
    db.session.add(Account(user_id=user.id, account_number=Account.new_number(), balance=Decimal("0.00")))
    db.session.commit()
    log_event("register", user.id, "new user registered")
    return jsonify(user.to_dict()), 201


@bp.post("/login")
@limiter.limit("10 per minute")
def login():
    d = request.get_json(silent=True) or {}
    email, pw = d.get("email"), d.get("password")
    user = User.query.filter_by(email=email.strip().lower()).first() if isinstance(email, str) else None
    generic = ApiError("Invalid credentials", 401)
    if user is None or not isinstance(pw, str):
        check_password_hash(_DUMMY, pw if isinstance(pw, str) else "")
        log_event("login_failed", None, "unknown email or malformed request")
        raise generic
    if user.locked_until and user.locked_until > utcnow():
        log_event("login_blocked_locked", user.id, "login attempt while locked")
        raise ApiError("Account temporarily locked", 423)
    if not check_password_hash(user.password_hash, pw) or not user.is_active:
        user.failed_attempts += 1
        if user.failed_attempts >= current_app.config["MAX_FAILED_LOGINS"]:
            user.locked_until = utcnow() + timedelta(minutes=current_app.config["LOCKOUT_MINUTES"])
            user.failed_attempts = 0
        db.session.commit()
        log_event("login_failed", user.id, "bad credentials or inactive")
        raise generic
    user.failed_attempts, user.locked_until = 0, None
    db.session.commit()
    log_event("login_success", user.id)
    return jsonify(access_token=create_access_token(identity=str(user.id)), user=user.to_dict())


@bp.post("/logout")
@jwt_required()
def logout():
    jwt_data = get_jwt()
    db.session.add(RevokedToken(jti=jwt_data["jti"]))
    db.session.commit()
    return jsonify(message="Logged out")


@bp.get("/me")
@jwt_required()
def me():
    return jsonify(current_user().to_dict())
