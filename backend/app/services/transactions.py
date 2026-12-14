import uuid
from decimal import Decimal, InvalidOperation
from sqlalchemy.exc import IntegrityError
from ..errors import ApiError
from ..extensions import db
from ..models import Account, Transaction

MAX_AMOUNT = Decimal("1000000.00")


def parse_amount(v):
    if isinstance(v, bool) or v is None:
        raise ApiError("Invalid amount")
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        raise ApiError("Invalid amount")
    if not d.is_finite() or d <= 0:
        raise ApiError("Amount must be positive")
    if d.as_tuple().exponent < -2:
        raise ApiError("Amount allows at most 2 decimal places")
    if d > MAX_AMOUNT:
        raise ApiError("Amount exceeds limit")
    return d


def _existing(user_id, key):
    if not key:
        return None
    return Transaction.query.filter_by(created_by=user_id, idempotency_key=key).first()


def _new(user_id, type_, amt, desc, key, sender=None, receiver=None, status="completed", reason=None):
    t = Transaction(ref=uuid.uuid4().hex, type=type_, amount=amt, description=desc, created_by=user_id,
                    idempotency_key=key, sender_account_id=sender, receiver_account_id=receiver,
                    status=status, failure_reason=reason)
    db.session.add(t)
    return t


def _commit(user_id, key):
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        dup = _existing(user_id, key)
        if dup:
            return dup
        raise ApiError("Transaction could not be completed", 409)
    return None


def _lock(*ids):
    rows = Account.query.filter(Account.id.in_(ids)).order_by(Account.id).with_for_update().all()
    return {a.id: a for a in rows}


def _check_active(acct, who="Account"):
    if acct.status != "active" or not acct.user.is_active:
        raise ApiError(f"{who} is not active", 403)


def deposit(user, amount, desc, key):
    amt = parse_amount(amount)
    if (dup := _existing(user.id, key)):
        return dup, True
    acct = _lock(user.account.id)[user.account.id]
    _check_active(acct)
    acct.balance += amt
    t = _new(user.id, "deposit", amt, desc, key, receiver=acct.id)
    return (_commit(user.id, key) or t), False


def withdraw(user, amount, desc, key):
    amt = parse_amount(amount)
    if (dup := _existing(user.id, key)):
        return dup, True
    acct = _lock(user.account.id)[user.account.id]
    _check_active(acct)
    if acct.balance < amt:
        _new(user.id, "withdraw", amt, desc, None, sender=acct.id, status="failed", reason="insufficient_funds")
        db.session.commit()
        raise ApiError("Insufficient balance", 422)
    acct.balance -= amt
    t = _new(user.id, "withdraw", amt, desc, key, sender=acct.id)
    return (_commit(user.id, key) or t), False


def transfer(user, to_number, amount, desc, key):
    amt = parse_amount(amount)
    if not isinstance(to_number, str):
        raise ApiError("Invalid recipient account")
    if (dup := _existing(user.id, key)):
        return dup, True
    target = Account.query.filter_by(account_number=to_number.strip()).first()
    if target is None:
        raise ApiError("Recipient account not found", 404)
    if target.id == user.account.id:
        raise ApiError("Cannot transfer to your own account")
    locked = _lock(user.account.id, target.id)
    src, dst = locked[user.account.id], locked[target.id]
    _check_active(src)
    _check_active(dst, "Recipient account")
    if src.balance < amt:
        _new(user.id, "transfer", amt, desc, None, sender=src.id, receiver=dst.id, status="failed", reason="insufficient_funds")
        db.session.commit()
        raise ApiError("Insufficient balance", 422)
    src.balance -= amt
    dst.balance += amt
    t = _new(user.id, "transfer", amt, desc, key, sender=src.id, receiver=dst.id)
    return (_commit(user.id, key) or t), False
