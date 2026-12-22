import os

from sqlalchemy.engine import make_url


BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))


def normalize_database_url(database_url):
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg2://", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg2://", 1)
    if not database_url.startswith("sqlite:"):
        return database_url

    url = make_url(database_url)
    database_path = url.database
    if (
        database_path
        and database_path != ":memory:"
        and not database_path.startswith("file:")
        and not os.path.isabs(database_path)
    ):
        database_path = os.path.abspath(os.path.join(BASE_DIR, database_path))
        url = url.set(database=database_path)
        return url.render_as_string(hide_password=False)

    return database_url


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-in-production")
    database_url = os.environ.get("DATABASE_URL", "sqlite:///" + os.path.join(BASE_DIR, "instance", "elomda.db"))
    SQLALCHEMY_DATABASE_URI = normalize_database_url(database_url)
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": int(os.environ.get("DATABASE_POOL_RECYCLE", "300")),
    }
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_UPLOAD_MB", "20")) * 1024 * 1024
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = os.environ.get("SESSION_COOKIE_SAMESITE", "Lax")
    PROXY_FIX_X_PREFIX = int(os.environ.get("PROXY_FIX_X_PREFIX", "0"))


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    TESTING = False
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true"
