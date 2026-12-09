"""Django settings for the Dream's Shopee storefront.

PostgreSQL is configured from environment variables (see .env.example) and the
custom user model lives in the ``store`` app.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Local development settings; real values live in .env (git-ignored).
load_dotenv(BASE_DIR / ".env")


def _env_int(name, default):
    """Read a whole number from the environment, falling back to ``default``."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


# Development-only key. Replace before any real deployment.
SECRET_KEY = "django-insecure-dream-shopee-frontend-only-key"

DEBUG = True
DEVELOPMENT_ORDER_PLACEMENT = os.environ.get("DEVELOPMENT_ORDER_PLACEMENT", "").lower() == "true"
ORDER_CANCELLATION_STATUSES = tuple(
    status.strip()
    for status in os.environ.get("ORDER_CANCELLATION_STATUSES", "pending,confirmed").split(",")
    if status.strip()
)

ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "store",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

ROOT_URLCONF = "dreamshopee.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "store.context_processors.storefront",
            ],
        },
    },
]

WSGI_APPLICATION = "dreamshopee.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "dreamshopee"),
        "USER": os.environ.get("POSTGRES_USER", "dreamshopee"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}

AUTH_USER_MODEL = "store.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Authentication redirects and session cookies.
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "account"
LOGOUT_REDIRECT_URL = "home"

SESSION_COOKIE_AGE = 60 * 60 * 24 * 14  # two weeks
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
CSRF_COOKIE_HTTPONLY = False

# Email. Development defaults to the console backend, which prints each message
# to the terminal instead of sending it. Set EMAIL_BACKEND and the SMTP values in
# .env to deliver real mail.
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = _env_int("EMAIL_PORT", 25)
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "").strip().lower() in {"1", "true", "yes", "on"}
EMAIL_USE_SSL = os.environ.get("EMAIL_USE_SSL", "").strip().lower() in {"1", "true", "yes", "on"}
EMAIL_TIMEOUT = _env_int("EMAIL_TIMEOUT", 10)
DEFAULT_FROM_EMAIL = os.environ.get(
    "DEFAULT_FROM_EMAIL", "Dream's Shopee <no-reply@dreamsshopee.in>"
)

# Public origin used in emailed links. Empty means "use the request's host",
# which is right locally but wrong behind a proxy that rewrites Host.
SITE_URL = os.environ.get("SITE_URL", "").strip().rstrip("/")

# Email verification links: lifetime in seconds and resend rate limits.
EMAIL_VERIFICATION_TIMEOUT = _env_int("EMAIL_VERIFICATION_TIMEOUT", 60 * 60 * 24 * 3)
EMAIL_VERIFICATION_RESEND_COOLDOWN = _env_int("EMAIL_VERIFICATION_RESEND_COOLDOWN", 60)
EMAIL_VERIFICATION_RESEND_LIMIT = _env_int("EMAIL_VERIFICATION_RESEND_LIMIT", 5)

# Password reset: link lifetime in seconds and request rate limits. Django's
# PasswordResetTokenGenerator uses PASSWORD_RESET_TIMEOUT and voids a token as
# soon as the password changes, so every link works once.
PASSWORD_RESET_TIMEOUT = _env_int("PASSWORD_RESET_TIMEOUT", 60 * 60)
PASSWORD_RESET_REQUEST_COOLDOWN = _env_int("PASSWORD_RESET_REQUEST_COOLDOWN", 60)
PASSWORD_RESET_REQUEST_LIMIT = _env_int("PASSWORD_RESET_REQUEST_LIMIT", 5)

# Extra origins allowed to POST, e.g. a tunnelled preview host. Comma-separated.
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]

LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Uploaded product photography. Served by Django only while DEBUG is on; a real
# deployment serves MEDIA_ROOT from the web server or object storage.
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
