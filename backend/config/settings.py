import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env(name, default=""):
    return os.environ.get(name, default)


DEBUG = env("DJANGO_DEBUG", "0") == "1"
SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-only-insecure-key"
    else:
        raise RuntimeError("DJANGO_SECRET_KEY must be set")

ALLOWED_HOSTS = [h for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "django_filters",
    "axes",
    "core",
    "accounts",
    "leads",
    "recordings",
    "whatsapp",
    "automation",
    "reports", "attendance", "projects",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "config.wsgi.application"

db_url = env("DATABASE_URL")
if db_url:
    u = urlparse(db_url)
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": u.path.lstrip("/"), "USER": u.username, "PASSWORD": u.password,
        "HOST": u.hostname, "PORT": u.port or 5432, "CONN_MAX_AGE": 60,
    }}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Brute-force lockout: 5 failures -> 30 min lock per (user, IP)
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=30)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "core.pagination.FlexPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.UserRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "user": "600/min", "login": "10/min", "refresh": "120/min", "wa_send": "40/min", "dial": "20/min", "ping": "120/min", "intake": "60/min", "recording_url": "60/min", "public": "120/min",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "UPDATE_LAST_LOGIN": True,
}

CORS_ALLOWED_ORIGINS = [o for o in env("CORS_ALLOWED_ORIGINS", "http://localhost:5173").split(",") if o]

CSRF_TRUSTED_ORIGINS = [o for o in env("CSRF_TRUSTED_ORIGINS", "").split(",") if o]
WHITENOISE_ROOT = BASE_DIR / "frontend_dist"  # the built React site, served at /

if not DEBUG:
    SECURE_SSL_REDIRECT = env("DJANGO_SSL_REDIRECT", "1") == "1"
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"

# S3
AWS_REGION = env("AWS_REGION", "ap-south-1")
S3_BUCKET = env("S3_BUCKET")
S3_KMS_KEY_ID = env("S3_KMS_KEY_ID")
S3_ENDPOINT_URL = env("S3_ENDPOINT_URL") or None
RECORDING_MAX_BYTES = int(env("RECORDING_MAX_MB", "200")) * 1024 * 1024
PRESIGN_UPLOAD_SECONDS = int(env("PRESIGN_UPLOAD_SECONDS", "900"))
PRESIGN_DOWNLOAD_SECONDS = int(env("PRESIGN_DOWNLOAD_SECONDS", "300"))
ALLOWED_AUDIO_TYPES = {
    "audio/mp4", "audio/m4a", "audio/x-m4a", "audio/aac", "audio/mpeg", "audio/wav",
    "audio/x-wav", "audio/ogg", "audio/webm", "audio/3gpp",
}

# Cloud telephony (Exotel)
EXOTEL_SID = env("EXOTEL_SID")
EXOTEL_API_KEY = env("EXOTEL_API_KEY")
EXOTEL_API_TOKEN = env("EXOTEL_API_TOKEN")
EXOTEL_SUBDOMAIN = env("EXOTEL_SUBDOMAIN", "api.exotel.com")
EXOTEL_CALLER_ID = env("EXOTEL_CALLER_ID")  # your ExoPhone (virtual number shown to the customer)
TELEPHONY_WEBHOOK_SECRET = env("TELEPHONY_WEBHOOK_SECRET")
PUBLIC_API_URL = env("PUBLIC_API_URL")  # e.g. https://leads.example.com (used for provider callbacks)
TELEPHONY_ANNOUNCES_RECORDING = env("TELEPHONY_ANNOUNCES_RECORDING", "0") == "1"  # set 1 once the ExoPhone plays a notice

# Lead sources
META_APP_SECRET = env("META_APP_SECRET")
META_VERIFY_TOKEN = env("META_VERIFY_TOKEN")
META_PAGE_ACCESS_TOKEN = env("META_PAGE_ACCESS_TOKEN")
META_PAGE_ID = env("META_PAGE_ID")  # optional: taken from the page token when blank
META_API_VERSION = env("META_API_VERSION", "v21.0")
META_SYNC_MINUTES = env("META_SYNC_MINUTES", "15")  # how often the lead pull runs by itself (min 5)
GOOGLE_ADS_WEBHOOK_KEY = env("GOOGLE_ADS_WEBHOOK_KEY")

# WhatsApp Business Cloud API (one company number shared by the whole team)
WHATSAPP_TOKEN = env("WHATSAPP_TOKEN")                  # permanent System User token
WHATSAPP_PHONE_NUMBER_ID = env("WHATSAPP_PHONE_NUMBER_ID")
WHATSAPP_VERIFY_TOKEN = env("WHATSAPP_VERIFY_TOKEN")
WHATSAPP_APP_SECRET = env("WHATSAPP_APP_SECRET") or env("META_APP_SECRET")
WHATSAPP_API_VERSION = env("WHATSAPP_API_VERSION", "v21.0")
