import secrets
from datetime import datetime, timezone
from decimal import Decimal
from .extensions import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False, default="user")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    failed_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    account = db.relationship("Account", uselist=False, back_populates="user")

    def to_dict(self):
        return {"id": self.id, "full_name": self.full_name, "email": self.email, "role": self.role,
                "is_active": self.is_active, "created_at": self.created_at.isoformat()}


class Account(db.Model):
    __tablename__ = "accounts"
    __table_args__ = (db.CheckConstraint("balance >= 0", name="ck_balance_nonneg"),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    account_number = db.Column(db.String(16), unique=True, nullable=False, index=True)
    account_type = db.Column(db.String(20), nullable=False, default="savings")
    balance = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    status = db.Column(db.String(10), nullable=False, default="active")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    user = db.relationship("User", back_populates="account")

    @staticmethod
    def new_number():
        return "SB" + "".join(secrets.choice("0123456789") for _ in range(10))

    @property
    def masked(self):
        return "SB******" + self.account_number[-4:]

    def to_dict(self, full=True):
        return {"account_number": self.account_number if full else self.masked,
                "masked_account_number": self.masked, "holder": self.user.full_name,
                "account_type": self.account_type, "balance": str(self.balance),
                "status": self.status, "created_at": self.created_at.isoformat()}


class Transaction(db.Model):
    __tablename__ = "transactions"
    __table_args__ = (db.UniqueConstraint("created_by", "idempotency_key", name="uq_idem"),
                      db.CheckConstraint("amount > 0", name="ck_amount_pos"))
    id = db.Column(db.Integer, primary_key=True)
    ref = db.Column(db.String(32), unique=True, nullable=False)
    type = db.Column(db.String(10), nullable=False, index=True)  # deposit|withdraw|transfer
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    sender_account_id = db.Column(db.Integer, db.ForeignKey("accounts.id"), index=True)
    receiver_account_id = db.Column(db.Integer, db.ForeignKey("accounts.id"), index=True)
    description = db.Column(db.String(200))
    status = db.Column(db.String(10), nullable=False, default="completed", index=True)
    failure_reason = db.Column(db.String(100))
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    idempotency_key = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    sender = db.relationship("Account", foreign_keys=[sender_account_id])
    receiver = db.relationship("Account", foreign_keys=[receiver_account_id])

    def to_dict(self, viewer_account_id=None):
        def party(acct, label):
            if acct is None:
                return label
            return {"name": acct.user.full_name, "account": acct.account_number if acct.id == viewer_account_id else acct.masked}
        return {"id": self.id, "ref": self.ref, "type": self.type, "amount": str(self.amount),
                "sender": party(self.sender, "CASH"), "receiver": party(self.receiver, "CASH"),
                "description": self.description, "status": self.status,
                "failure_reason": self.failure_reason, "created_at": self.created_at.isoformat()}


class SecurityLog(db.Model):
    __tablename__ = "security_logs"
    id = db.Column(db.Integer, primary_key=True)
    event_type = db.Column(db.String(40), nullable=False, index=True)
    user_id = db.Column(db.Integer, index=True)
    ip = db.Column(db.String(45))
    detail = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    def to_dict(self):
        return {"id": self.id, "event_type": self.event_type, "user_id": self.user_id, "ip": self.ip,
                "detail": self.detail, "created_at": self.created_at.isoformat()}


class RevokedToken(db.Model):
    __tablename__ = "refresh_tokens"  # token revocation list (JWT ids only, never token values)
    id = db.Column(db.Integer, primary_key=True)
    jti = db.Column(db.String(64), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
