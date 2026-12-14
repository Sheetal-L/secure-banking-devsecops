import pytest
from app import create_app
from app.extensions import db
from app.models import User


@pytest.fixture()
def app():
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


PW = "Str0ng!Pass"


def register(client, email, name="Test User", pw=PW):
    return client.post("/api/auth/register", json={"full_name": name, "email": email, "password": pw, "confirm_password": pw})


def login(client, email, pw=PW):
    r = client.post("/api/auth/login", json={"email": email, "password": pw})
    return r


@pytest.fixture()
def make_user(client):
    def _make(email, admin=False):
        assert register(client, email).status_code == 201
        if admin:
            u = User.query.filter_by(email=email).one(); u.role = "admin"; db.session.commit()
        tok = login(client, email).get_json()["access_token"]
        acct = client.get("/api/accounts/me", headers={"Authorization": f"Bearer {tok}"}).get_json()
        return {"Authorization": f"Bearer {tok}"}, acct["account_number"]
    return _make
