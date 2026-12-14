import re
from functools import wraps
from flask import request
from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
from ..errors import ApiError
from ..extensions import db
from ..models import SecurityLog, User

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")


def log_event(event_type, user_id=None, detail=None):
    """Audit log. Callers must never pass passwords or tokens in `detail`."""
    db.session.add(SecurityLog(event_type=event_type, user_id=user_id, ip=request.remote_addr,
                               detail=(detail or "")[:300]))
    db.session.commit()


def validate_password(pw):
    if not isinstance(pw, str) or len(pw) < 8 or len(pw) > 128:
        raise ApiError("Password must be 8-128 characters")
    if not (re.search(r"[a-z]", pw) and re.search(r"[A-Z]", pw) and re.search(r"\d", pw) and re.search(r"[^\w\s]", pw)):
        raise ApiError("Password needs upper, lower, digit and special character")


def clean_str(v, field, max_len, required=True):
    if v is None or v == "":
        if required:
            raise ApiError(f"{field} is required")
        return None
    if not isinstance(v, str) or len(v.strip()) > max_len:
        raise ApiError(f"{field} is invalid")
    return v.strip()


def current_user():
    user = db.session.get(User, int(get_jwt_identity()))
    if user is None or not user.is_active:
        raise ApiError("Account unavailable", 401)
    return user


def admin_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        verify_jwt_in_request()
        user = current_user()
        if user.role != "admin":  # role always read from DB, never from the token
            log_event("unauthorized_access", user.id, f"non-admin hit {request.path}")
            raise ApiError("Forbidden", 403)
        return fn(*a, **kw)
    return wrapper
