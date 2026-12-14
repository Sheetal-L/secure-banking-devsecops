from .auth import bp as auth_bp
from .banking import accounts_bp, tx_bp, users_bp
from .admin import bp as admin_bp
from .health import bp as health_bp


def register_blueprints(app):
    for b in (auth_bp, accounts_bp, tx_bp, users_bp, admin_bp, health_bp):
        app.register_blueprint(b)
