import os
import secrets
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = secrets.token_urlsafe(64)
    else:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is off. "
            "Fix: export a long random DJANGO_SECRET_KEY."
        )

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "herd",
    "messaging",
    "assistant",
    "simulator",
    "tests",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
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

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
DATABASE_SSLMODE = os.environ.get("DATABASE_SSLMODE", "").strip()
if DATABASE_URL:
    try:
        database = dj_database_url.parse(DATABASE_URL)
    except ValueError as exc:
        raise ImproperlyConfigured(
            "DATABASE_URL is invalid. Fix: use a postgres:// URL with encoded credentials."
        ) from exc
    engine = database.get("ENGINE", "")
    if not DEBUG and engine != "django.db.backends.postgresql":
        raise ImproperlyConfigured(
            "DATABASE_URL must point to PostgreSQL when DJANGO_DEBUG is off. "
            "Fix: set a postgres:// or postgresql:// URL."
        )
    if engine == "django.db.backends.postgresql":
        options = dict(database.get("OPTIONS") or {})
        sslmode = str(options.get("sslmode") or DATABASE_SSLMODE or "").strip()
        if not sslmode and not DEBUG:
            sslmode = "require"
        if not DEBUG and sslmode not in {"require", "verify-ca", "verify-full"}:
            raise ImproperlyConfigured(
                "sslmode must be require, verify-ca, or verify-full when DJANGO_DEBUG is off. "
                "Fix: use require, verify-ca, or verify-full in DATABASE_URL or DATABASE_SSLMODE."
            )
        if sslmode:
            options["sslmode"] = sslmode
        options["pool"] = {
            "min_size": 1,
            "max_size": int(os.environ.get("DATABASE_POOL_SIZE", "4")),
        }
        database["OPTIONS"] = options
        database["CONN_HEALTH_CHECKS"] = True
    DATABASES = {"default": database}
elif DEBUG:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(BASE_DIR / "db.sqlite3"),
            "OPTIONS": {"transaction_mode": "IMMEDIATE"},
        }
    }
else:
    raise ImproperlyConfigured(
        "DATABASE_URL must be set when DJANGO_DEBUG is off. "
        "Fix: set a postgres:// or postgresql:// URL in the environment."
    )

MESSAGE_QUEUE = DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"
if MESSAGE_QUEUE:
    INSTALLED_APPS.insert(0, "procrastinate.contrib.django")
WORKER_CONCURRENCY = int(os.environ.get("WORKER_CONCURRENCY", "20"))

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Boa_Vista"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

if not DEBUG:
    SECURE_SSL_REDIRECT = os.environ.get("DJANGO_SECURE_SSL_REDIRECT", "1") == "1"
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

WEBHOOK_TOKEN = os.environ.get("WEBHOOK_TOKEN", "").strip()
EXTRACTION_PROVIDER = os.environ.get("EXTRACTION_PROVIDER", "fake")
TRANSCRIPTION_PROVIDER = os.environ.get("TRANSCRIPTION_PROVIDER", "fake")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
WHISPER_API_KEY = os.environ.get("WHISPER_API_KEY", "")
WHISPER_BASE_URL = os.environ.get("WHISPER_BASE_URL", "https://api.openai.com/v1")
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "whisper-1")
WHATSAPP_VERIFY_TOKEN = os.environ.get("WHATSAPP_VERIFY_TOKEN", "").strip()
WHATSAPP_ACCESS_TOKEN = os.environ.get("WHATSAPP_ACCESS_TOKEN", "").strip()
WHATSAPP_PHONE_NUMBER_ID = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
WHATSAPP_GRAPH_VERSION = os.environ.get("WHATSAPP_GRAPH_VERSION", "v27.0").strip() or "v27.0"
WHATSAPP_APP_SECRET = os.environ.get("WHATSAPP_APP_SECRET", "").strip()
if not DEBUG:
    missing = [
        name
        for name, value in (
            ("WEBHOOK_TOKEN", WEBHOOK_TOKEN),
            ("WHATSAPP_VERIFY_TOKEN", WHATSAPP_VERIFY_TOKEN),
            ("WHATSAPP_APP_SECRET", WHATSAPP_APP_SECRET),
            ("WHATSAPP_ACCESS_TOKEN", WHATSAPP_ACCESS_TOKEN),
            ("WHATSAPP_PHONE_NUMBER_ID", WHATSAPP_PHONE_NUMBER_ID),
        )
        if not value
    ]
    if missing:
        raise ImproperlyConfigured(
            "Missing required settings when DJANGO_DEBUG is off: "
            + ", ".join(missing)
            + ". Fix: set them in the environment."
        )
    if WHATSAPP_VERIFY_TOKEN == WEBHOOK_TOKEN:
        raise ImproperlyConfigured(
            "WHATSAPP_VERIFY_TOKEN must differ from WEBHOOK_TOKEN when DJANGO_DEBUG is off. "
            "Fix: set two different values in the environment."
        )
