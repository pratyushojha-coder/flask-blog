"""
config.py — Configuration classes for all environments.

Flask reads settings from app.config. We use class inheritance to share
common settings and override per environment.
"""
import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()  # Load .env file into os.environ


class Config:
    """Base configuration — shared by all environments."""

    # ------------------------------------------------------------------ #
    # CORE FLASK SETTINGS
    # ------------------------------------------------------------------ #
    SECRET_KEY = os.environ.get('SECRET_KEY', 'fallback-dev-key-never-use-in-prod')

    # ------------------------------------------------------------------ #
    # DATABASE
    # ------------------------------------------------------------------ #
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', 'sqlite:///blog.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False  # Suppress deprecation warning
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_pre_ping': True,   # Verify connections before use
        'pool_recycle': 300,     # Recycle connections every 5 min
    }

    # ------------------------------------------------------------------ #
    # EMAIL (Flask-Mail)
    # ------------------------------------------------------------------ #
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'localhost')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'True').lower() == 'true'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_USERNAME', 'noreply@flaskblog.com')

    # ------------------------------------------------------------------ #
    # FILE UPLOADS
    # ------------------------------------------------------------------ #
    UPLOAD_FOLDER = os.environ.get('UPLOAD_FOLDER', 'app/static/uploads')
    MAX_CONTENT_LENGTH = int(os.environ.get('MAX_CONTENT_LENGTH', 16 * 1024 * 1024))  # 16 MB
    ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

    # ------------------------------------------------------------------ #
    # PAGINATION
    # ------------------------------------------------------------------ #
    POSTS_PER_PAGE = 9
    COMMENTS_PER_PAGE = 20
    USERS_PER_PAGE = 20

    # ------------------------------------------------------------------ #
    # SESSION & COOKIES
    # ------------------------------------------------------------------ #
    PERMANENT_SESSION_LIFETIME = timedelta(days=31)
    SESSION_COOKIE_HTTPONLY = True   # JS cannot read cookie
    SESSION_COOKIE_SAMESITE = 'Lax'  # CSRF protection

    # ------------------------------------------------------------------ #
    # CACHING (Flask-Caching)
    # ------------------------------------------------------------------ #
    CACHE_TYPE = 'SimpleCache'         # Use 'RedisCache' in production
    CACHE_DEFAULT_TIMEOUT = 300        # 5 minutes

    # ------------------------------------------------------------------ #
    # RATE LIMITING (Flask-Limiter)
    # ------------------------------------------------------------------ #
    RATELIMIT_STORAGE_URI = 'memory://'  # Use redis:// in production
    RATELIMIT_DEFAULT = '200 per day;50 per hour'

    # ------------------------------------------------------------------ #
    # SITE META
    # ------------------------------------------------------------------ #
    SITE_NAME = 'Blog plateform'
    SITE_DESCRIPTION = 'A full-featured blog built'
    POSTS_PER_RSS = 20


class DevelopmentConfig(Config):
    """Development — debug mode, SQLite, verbose errors."""
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///blog_dev.db'
    SQLALCHEMY_ECHO = False          # Set True to see generated SQL
    WTF_CSRF_ENABLED = True
    SESSION_COOKIE_SECURE = False    # Allow http in development
    CACHE_TYPE = 'SimpleCache'


class TestingConfig(Config):
    """Testing — in-memory DB, CSRF disabled, fast bcrypt."""
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False         # Can't generate CSRF tokens in tests
    BCRYPT_LOG_ROUNDS = 4            # Faster hashing in tests
    MAIL_SUPPRESS_SEND = True        # Don't actually send emails
    SESSION_COOKIE_SECURE = False
    CACHE_TYPE = 'SimpleCache'
    RATELIMIT_ENABLED = False        # Disable rate limiting in tests


class ProductionConfig(Config):
    """Production — strict security, PostgreSQL, Redis cache."""
    DEBUG = False
    TESTING = False

    # MUST be set as environment variable — never hardcode
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL')
    SECRET_KEY = os.environ.get('SECRET_KEY')  # Override — must exist

    # Strict cookie security over HTTPS
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_SAMESITE = 'Strict'
    REMEMBER_COOKIE_SECURE = True
    REMEMBER_COOKIE_HTTPONLY = True

    # Redis-backed cache
    CACHE_TYPE = 'RedisCache'
    CACHE_REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')

    # Redis for rate limiting
    RATELIMIT_STORAGE_URI = os.environ.get('REDIS_URL', 'redis://localhost:6379/1')


# Map string names to config classes — used in create_app()
config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig,
}
