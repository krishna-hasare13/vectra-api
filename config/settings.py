"""
Django settings for VECTRA – warehouse management platform.

Environment loading strategy (12-Factor):
  1. OS / CI environment variables always win.
  2. .env file is loaded next (missing file is silently ignored).
  3. Coded defaults apply last.

This means local evaluation works without creating a .env file.
"""

import os
from datetime import timedelta
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Base directory and environment loading
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent

# override=False means already-set OS variables are never overwritten by .env.
load_dotenv(BASE_DIR / ".env", override=False)

# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------

# Development-only placeholder – clearly labelled, never suitable for prod.
_DEV_SECRET_KEY = (
    "django-insecure-vectra-dev-only-do-not-use-in-production-aB3kX9mQ"
)

DEBUG = os.environ.get("DEBUG", "True").strip().lower() in ("1", "true", "yes")

SECRET_KEY = os.environ.get("SECRET_KEY", _DEV_SECRET_KEY if DEBUG else "")

# Hard-fail at startup in production when no real key is configured.
if not DEBUG and (not SECRET_KEY or SECRET_KEY == _DEV_SECRET_KEY):
    raise RuntimeError(
        "SECRET_KEY environment variable must be set to a real secret value "
        "when DEBUG is False."
    )

# ---------------------------------------------------------------------------
# Allowed hosts
#
# Never default to wildcard "*".
# Local dev: localhost + 127.0.0.1 (safe; loopback only).
# Production: explicitly set DJANGO_ALLOWED_HOSTS=api.yourdomain.com
# ---------------------------------------------------------------------------

_raw_hosts = os.environ.get("DJANGO_ALLOWED_HOSTS", "")
ALLOWED_HOSTS = (
    [h.strip() for h in _raw_hosts.split(",") if h.strip()]
    or ["localhost", "127.0.0.1"]
)

# Render provides RENDER_EXTERNAL_HOSTNAME containing the exact assigned hostname
# (e.g. vectra-api.onrender.com or vectra-api-xxxx.onrender.com).
_render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)

# ---------------------------------------------------------------------------
# Application definition
# ---------------------------------------------------------------------------

INSTALLED_APPS = [
    # Django built-ins
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",  # enables refresh-token revocation
    "drf_spectacular",
    # Local apps
    "core",
    "accounts",
    "warehouse",
    "analytics",
    "shuttle",
]

MIDDLEWARE = [
    # CorsMiddleware MUST be before CommonMiddleware (django-cors-headers docs).
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ---------------------------------------------------------------------------
# Database
#
# Selection strategy:
#   1. When DATABASE_URL is provided, configure PostgreSQL via dj-database-url.
#      Neon PostgreSQL requires SSL (ssl_require=True).
#   2. When DATABASE_URL is absent:
#      - If DEBUG=False (production), hard-fail to prevent ephemeral SQLite.
#      - If DEBUG=True (local dev / assessment evaluator), use SQLite via SQLITE_PATH.
# ---------------------------------------------------------------------------

_raw_database_url = os.environ.get("DATABASE_URL", "").strip()

if _raw_database_url:
    DATABASES = {
        "default": dj_database_url.config(
            default=_raw_database_url,
            conn_max_age=int(os.environ.get("DB_CONN_MAX_AGE", "600")),
            conn_health_checks=True,
            ssl_require=True,
        )
    }
elif not DEBUG:
    raise RuntimeError(
        "DATABASE_URL environment variable must be set when DEBUG is False. "
        "Production instances on Render must use persistent PostgreSQL."
    )
else:
    # SQLITE_PATH: absolute path, or path relative to BASE_DIR.
    # Falls back to BASE_DIR/db.sqlite3 when unset.
    _sqlite_path = os.environ.get("SQLITE_PATH", "")
    if _sqlite_path:
        _db_name = (
            Path(_sqlite_path)
            if Path(_sqlite_path).is_absolute()
            else BASE_DIR / _sqlite_path
        )
    else:
        _db_name = BASE_DIR / "db.sqlite3"

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": _db_name,
        }
    }

# ---------------------------------------------------------------------------
# Password validation
# ---------------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static files & WhiteNoise
# ---------------------------------------------------------------------------

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# CORS & CSRF
# ---------------------------------------------------------------------------

# Explicit whitelist only – never enable CORS_ALLOW_ALL_ORIGINS.
# CORS_ALLOWED_ORIGINS: comma-separated list, e.g.:
#   CORS_ALLOWED_ORIGINS=https://vectra-ui.vercel.app,http://localhost:5173
_raw_cors = os.environ.get("CORS_ALLOWED_ORIGINS", "")
if _raw_cors:
    CORS_ALLOWED_ORIGINS = [o.strip() for o in _raw_cors.split(",") if o.strip()]
elif DEBUG:
    # Safe loopback fallback for local development only
    CORS_ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
else:
    CORS_ALLOWED_ORIGINS = []

# Allow credentials so the browser can forward the Authorization header.
CORS_ALLOW_CREDENTIALS = True

# CSRF trusted origins for POST requests from hosted frontend
_raw_csrf = os.environ.get("CSRF_TRUSTED_ORIGINS", "")
if _raw_csrf:
    CSRF_TRUSTED_ORIGINS = [o.strip() for o in _raw_csrf.split(",") if o.strip()]
elif _raw_cors:
    CSRF_TRUSTED_ORIGINS = [o.strip() for o in _raw_cors.split(",") if o.strip()]
elif DEBUG:
    CSRF_TRUSTED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
else:
    CSRF_TRUSTED_ORIGINS = []

if _render_host:
    _render_origin = f"https://{_render_host}"
    if _render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_render_origin)

# ---------------------------------------------------------------------------
# HTTPS, Reverse Proxy & Production Headers
# ---------------------------------------------------------------------------

# Render terminates SSL at the reverse proxy and forwards HTTP to the container.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Configurable HTTPS redirect (keep False locally to preserve evaluator runs over HTTP)
SECURE_SSL_REDIRECT = os.environ.get("SECURE_SSL_REDIRECT", "False").strip().lower() in ("true", "1")

# Cookie and frame security
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "accounts.authentication.VersionedJWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

# ---------------------------------------------------------------------------
# Simple JWT
#
# Security note: blacklisting a refresh token prevents it from being used to
# obtain new access tokens, but does NOT revoke access tokens that have already
# been issued. Access tokens remain valid until they expire (15 minutes).
# To revoke access tokens before expiry, implement a server-side token store
# or reduce ACCESS_TOKEN_LIFETIME further.
# ---------------------------------------------------------------------------

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    # Requires rest_framework_simplejwt.token_blacklist in INSTALLED_APPS.
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "UPDATE_LAST_LOGIN": False,
    # Invalidate previously issued access tokens when password is changed
    "CHECK_REVOKE_TOKEN": True,
    "REVOKE_TOKEN_CLAIM": "hash_password",
}

# ---------------------------------------------------------------------------
# drf-spectacular (OpenAPI / Swagger)
# ---------------------------------------------------------------------------

SPECTACULAR_SETTINGS = {
    "TITLE": "VECTRA - Warehouse Management System API",
    "DESCRIPTION": "Warehouse Management System API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.AllowAny"],
}
