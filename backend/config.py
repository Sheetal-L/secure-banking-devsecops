import os, secrets
from datetime import timedelta


def _secret(name):
    val = os.environ.get(name)
    if val:
        return val
    if os.environ.get("APP_ENV", "development") == "production":
        raise RuntimeError(f"{name} must be set in production")
    return secrets.token_hex(32)  # ephemeral dev secret


class BaseConfig:
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 16 * 1024
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=30)
    JSON_SORT_KEYS = False
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_ENABLED = True
    CORS_ORIGINS = [o for o in os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",") if o]
    MAX_FAILED_LOGINS = 5
    LOCKOUT_MINUTES = 15
    DEBUG = False

    def __init__(self):
        self.SECRET_KEY = _secret("SECRET_KEY")
        self.JWT_SECRET_KEY = _secret("JWT_SECRET_KEY")
        self.SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///dev.db")


class TestConfig(BaseConfig):
    TESTING = True
    RATELIMIT_ENABLED = False

    def __init__(self):
        super().__init__()
        from sqlalchemy.pool import StaticPool
        self.SQLALCHEMY_DATABASE_URI = "sqlite://"
        self.SQLALCHEMY_ENGINE_OPTIONS = {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}


config_by_name = {"development": BaseConfig, "production": BaseConfig, "testing": TestConfig}
