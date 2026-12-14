import threading
from decimal import Decimal
from app.extensions import db
from app.models import Account, SecurityLog
from conftest import register, login, PW


def dep(c, h, amt, **kw):
    return c.post("/api/transactions/deposit", json={"amount": amt, **kw}, headers=h)


# ---------- auth ----------
def test_register_ok_and_duplicate(client):
    assert register(client, "a@x.com").status_code == 201
    assert register(client, "a@x.com").status_code == 409


def test_register_weak_password_and_mismatch(client):
    assert register(client, "b@x.com", pw="weak").status_code == 400
    r = client.post("/api/auth/register", json={"full_name": "N", "email": "c@x.com", "password": PW, "confirm_password": "other"})
    assert r.status_code == 400


def test_login_invalid_credentials_generic(client):
    register(client, "a@x.com")
    r1 = login(client, "a@x.com", "Wrong!Pass1")
    r2 = login(client, "nobody@x.com")
    assert r1.status_code == r2.status_code == 401
    assert r1.get_json() == r2.get_json()


def test_bruteforce_lockout(client):
    register(client, "a@x.com")
    for _ in range(5):
        login(client, "a@x.com", "Wrong!Pass1")
    assert login(client, "a@x.com").status_code == 423  # correct password still blocked


def test_jwt_required_and_logout_revokes(client, make_user):
    assert client.get("/api/auth/me").status_code == 401
    h, _ = make_user("a@x.com")
    assert client.get("/api/auth/me", headers=h).status_code == 200
    client.post("/api/auth/logout", headers=h)
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_response_never_contains_password_hash(client, make_user):
    h, _ = make_user("a@x.com")
    assert "password" not in client.get("/api/users/me", headers=h).get_data(as_text=True).lower()


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff" and "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


# ---------- RBAC ----------
def test_admin_endpoints_forbidden_for_user_and_logged(client, make_user):
    h, _ = make_user("a@x.com")
    for path in ("dashboard", "users", "transactions", "security-logs"):
        assert client.get(f"/api/admin/{path}", headers=h).status_code == 403
    assert client.get("/api/admin/users").status_code == 401
    assert SecurityLog.query.filter_by(event_type="unauthorized_access").count() >= 1


def test_admin_access_and_status_change(client, make_user):
    ah, _ = make_user("admin@x.com", admin=True)
    uh, _ = make_user("u@x.com")
    assert client.get("/api/admin/dashboard", headers=ah).status_code == 200
    uid = client.get("/api/users/me", headers=uh).get_json()["id"]
    assert client.put(f"/api/admin/users/{uid}/status", json={"is_active": False}, headers=ah).status_code == 200
    assert login(client, "u@x.com").status_code == 401
    assert client.get("/api/auth/me", headers=uh).status_code == 401  # existing token dies too
    assert client.put(f"/api/admin/users/{uid}/status", json={"is_active": False}, headers=uh).status_code in (401, 403)


def test_no_privilege_escalation_via_profile_update(client, make_user):
    h, _ = make_user("a@x.com")
    client.put("/api/users/me", json={"full_name": "New", "role": "admin"}, headers=h)
    assert client.get("/api/admin/users", headers=h).status_code == 403


# ---------- money ----------
def test_deposit_withdraw_balance(client, make_user):
    h, _ = make_user("a@x.com")
    assert dep(client, h, "100.50").status_code == 201
    r = client.post("/api/transactions/withdraw", json={"amount": 40.25}, headers=h)
    assert r.status_code == 201
    assert client.get("/api/accounts/balance", headers=h).get_json()["balance"] == "60.25"


def test_negative_zero_invalid_amounts_rejected(client, make_user):
    h, _ = make_user("a@x.com")
    for bad in (-5, 0, "abc", None, True, "1.234", "NaN", "Infinity", 10**9):
        assert dep(client, h, bad).status_code == 400, bad
    assert client.get("/api/accounts/balance", headers=h).get_json()["balance"] == "0.00"


def test_insufficient_balance(client, make_user):
    h, _ = make_user("a@x.com")
    dep(client, h, 10)
    assert client.post("/api/transactions/withdraw", json={"amount": 10.01}, headers=h).status_code == 422
    assert client.get("/api/accounts/balance", headers=h).get_json()["balance"] == "10.00"
    hist = client.get("/api/transactions?status=failed", headers=h).get_json()
    assert hist["total"] == 1


def test_transfer_ok_and_invalid(client, make_user):
    h1, n1 = make_user("a@x.com"); h2, n2 = make_user("b@x.com")
    dep(client, h1, 100)
    t = lambda to, amt: client.post("/api/transactions/transfer", json={"to_account": to, "amount": amt}, headers=h1)
    assert t(n2, 30).status_code == 201
    assert client.get("/api/accounts/balance", headers=h2).get_json()["balance"] == "30.00"
    assert t("SB0000000000", 1).status_code == 404
    assert t(n1, 1).status_code == 400          # self transfer
    assert t(n2, 500).status_code == 422        # insufficient
    assert t(n2, -1).status_code == 400


def test_idempotency_prevents_duplicate_execution(client, make_user):
    h1, _ = make_user("a@x.com"); h2, n2 = make_user("b@x.com")
    dep(client, h1, 100)
    hdr = {**h1, "Idempotency-Key": "k-1"}
    r1 = client.post("/api/transactions/transfer", json={"to_account": n2, "amount": 10}, headers=hdr)
    r2 = client.post("/api/transactions/transfer", json={"to_account": n2, "amount": 10}, headers=hdr)
    assert r1.status_code == 201 and r2.status_code == 200
    assert r1.get_json()["ref"] == r2.get_json()["ref"]
    assert client.get("/api/accounts/balance", headers=h1).get_json()["balance"] == "90.00"


def test_transfer_to_frozen_account_rejected(client, make_user):
    ah, _ = make_user("admin@x.com", admin=True)
    h1, _ = make_user("a@x.com"); h2, n2 = make_user("b@x.com")
    dep(client, h1, 50)
    uid = client.get("/api/users/me", headers=h2).get_json()["id"]
    client.put(f"/api/admin/users/{uid}/status", json={"is_active": False}, headers=ah)
    assert client.post("/api/transactions/transfer", json={"to_account": n2, "amount": 5}, headers=h1).status_code == 403


# ---------- history / IDOR ----------
def test_history_isolated_and_idor_blocked(client, make_user):
    h1, _ = make_user("a@x.com"); h2, _ = make_user("b@x.com")
    tid = dep(client, h1, 20).get_json()["id"]
    assert client.get(f"/api/transactions/{tid}", headers=h1).status_code == 200
    assert client.get(f"/api/transactions/{tid}", headers=h2).status_code == 404
    assert client.get("/api/transactions", headers=h2).get_json()["total"] == 0


def test_history_filters_and_pagination(client, make_user):
    h, _ = make_user("a@x.com")
    for _ in range(12):
        dep(client, h, 1, description="coffee")
    client.post("/api/transactions/withdraw", json={"amount": 1}, headers=h)
    page = client.get("/api/transactions?per_page=5&page=3", headers=h).get_json()
    assert page["total"] == 13 and len(page["items"]) == 3
    assert client.get("/api/transactions?type=withdraw", headers=h).get_json()["total"] == 1
    assert client.get("/api/transactions?q=coffee", headers=h).get_json()["total"] == 12
    assert client.get("/api/transactions?q=' OR 1=1 --", headers=h).get_json()["total"] == 0
    assert client.get("/api/transactions?date_from=garbage", headers=h).status_code == 400


def test_admin_sees_all_transactions(client, make_user):
    ah, _ = make_user("admin@x.com", admin=True); h, _ = make_user("a@x.com")
    dep(client, h, 5)
    assert client.get("/api/admin/transactions", headers=ah).get_json()["total"] == 1


# ---------- profile ----------
def test_password_change(client, make_user):
    h, _ = make_user("a@x.com")
    assert client.put("/api/users/me/password", json={"current_password": "bad", "new_password": "N3w!Passw0rd"}, headers=h).status_code == 403
    assert client.put("/api/users/me/password", json={"current_password": PW, "new_password": "weak"}, headers=h).status_code == 400
    assert client.put("/api/users/me/password", json={"current_password": PW, "new_password": "N3w!Passw0rd"}, headers=h).status_code == 200
    assert login(client, "a@x.com", "N3w!Passw0rd").status_code == 200


def test_audit_log_contains_no_secrets(client, make_user):
    h, _ = make_user("a@x.com"); login(client, "a@x.com", "Wrong!Pass1")
    blob = " ".join((e.detail or "") for e in SecurityLog.query.all())
    assert "Wrong!Pass1" not in blob and PW not in blob and "eyJ" not in blob


def test_health_and_metrics(client):
    assert client.get("/api/health").get_json()["status"] == "ok"
    client.get("/api/health")
    assert b"http_requests_total" in client.get("/metrics").data


def test_db_constraint_blocks_negative_balance(app, make_user):
    make_user("a@x.com")
    acct = Account.query.first(); acct.balance = Decimal("-1")
    try:
        db.session.commit(); raised = False
    except Exception:
        db.session.rollback(); raised = True
    assert raised
