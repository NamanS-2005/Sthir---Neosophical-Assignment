import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
LOCAL_SECRET = "local-demo-key-replace-before-deploying-with-a-long-secret"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", LOCAL_SECRET)
DEBUG = os.getenv("DJANGO_DEBUG") == "true"
PUBLIC_ORIGIN = os.getenv("PUBLIC_ORIGIN", "http://localhost:8080").rstrip("/")
ORIGIN = urlsplit(PUBLIC_ORIGIN)
LOCAL_ORIGIN = ORIGIN.hostname in {"localhost", "127.0.0.1", "::1"}
DEMO_MODE = os.getenv("DEMO_MODE", "false") == "true"
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false") == "true"
if not LOCAL_ORIGIN and (DEMO_MODE or SECRET_KEY == LOCAL_SECRET or not COOKIE_SECURE or ORIGIN.scheme != "https"):
    raise ImproperlyConfigured("Public deployments require HTTPS, secure cookies, a custom secret, and demo mode disabled.")

ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
CSRF_TRUSTED_ORIGINS = [PUBLIC_ORIGIN]
CSRF_COOKIE_SECURE = COOKIE_SECURE
SESSION_COOKIE_SECURE = COOKIE_SECURE
CSRF_FAILURE_VIEW = "marketplace.authentication.csrf_failure"
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
AUTH_USER_MODEL = "marketplace.User"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
TIME_ZONE = "UTC"
USE_TZ = True
USE_I18N = True

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "marketplace",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.getenv("POSTGRES_HOST", "localhost"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
        "NAME": os.getenv("POSTGRES_DB", "sessions"),
        "USER": os.getenv("POSTGRES_USER", "sessions"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", "local-postgres-password"),
        "CONN_MAX_AGE": 60,
    }
}
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "marketplace_cache",
        "OPTIONS": {"MAX_ENTRIES": 10000},
    }
}
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_THROTTLE_RATES": {"booking": "20/min", "upload": "12/min"},
    "COERCE_DECIMAL_TO_STRING": True,
}
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=5),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}

GITHUB_CLIENT_ID = os.getenv("GITHUB_CLIENT_ID", "").strip()
GITHUB_CLIENT_SECRET = os.getenv("GITHUB_CLIENT_SECRET", "").strip()
GITHUB_ENABLED = bool(GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET)
GITHUB_CREATOR_IDS = set(os.getenv("GITHUB_CREATOR_IDS", "").replace(" ", "").split(",")) - {""}
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "").strip()
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
RAZORPAY_ENABLED = (
    RAZORPAY_KEY_ID.startswith("rzp_test_") and bool(RAZORPAY_KEY_SECRET)
    and (LOCAL_ORIGIN or bool(RAZORPAY_WEBHOOK_SECRET))
)
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "localhost:9000")
MINIO_ROOT_USER = os.getenv("MINIO_ROOT_USER", "local-minio")
MINIO_ROOT_PASSWORD = os.getenv("MINIO_ROOT_PASSWORD", "local-minio-password")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "session-images")
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
