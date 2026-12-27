"""
Django settings for shooties_pos project.
"""

from pathlib import Path
import os

# ---------------------------
# BASE DIR
# ---------------------------
BASE_DIR = Path(__file__).resolve().parent.parent

# ---------------------------
# Read .env manually
# ---------------------------
env_path = BASE_DIR / ".env"
if env_path.exists():
    with open(env_path) as f:
        for line in f:
            if line.strip() and not line.startswith("#"):
                key, value = line.strip().split("=", 1)
                value = value.strip().strip('"').strip("'")
                os.environ[key] = value

# ---------------------------
# SECURITY
# ---------------------------
SECRET_KEY = os.environ.get("SECRET_KEY", "django-insecure-temp-key")
DEBUG = os.environ.get("DEBUG", "True").lower() in ("true", "1", "yes")
MEMBER_PAYMENT_PLACEHOLDER = os.environ.get('MEMBER_PAYMENT_PLACEHOLDER', str(DEBUG)).lower() in ('true', '1', 'yes')

# DOKU Checkout for member QRIS. Without keys, members cannot pay online (local demo uses a simulation).
DOKU_CLIENT_ID = os.environ.get('DOKU_CLIENT_ID', '')
DOKU_SECRET_KEY = os.environ.get('DOKU_SECRET_KEY', '')
DOKU_ENV = os.environ.get('DOKU_ENV', 'sandbox').lower()
DOKU_PAYMENT_MINUTES = 5
DOKU_TIMEOUT = 15
# Member password reset over WhatsApp (inbound webhook only). Off until all four values are set.
WHATSAPP_NUMBER = ''.join(c for c in os.environ.get('WHATSAPP_NUMBER', '') if c.isdigit())  # 628…
WHATSAPP_PHONE_NUMBER_ID = os.environ.get('WHATSAPP_PHONE_NUMBER_ID', '')
WHATSAPP_APP_SECRET = os.environ.get('WHATSAPP_APP_SECRET', '')
WHATSAPP_VERIFY_TOKEN = os.environ.get('WHATSAPP_VERIFY_TOKEN', '')
# Local preview only: simulate the WhatsApp message. Keep it off everywhere else.
WHATSAPP_DEMO = os.environ.get('WHATSAPP_DEMO', 'False').lower() in ('true', '1', 'yes')
# Vercel's file system is read-only, so SQLite can't save anything there: default to PostgreSQL.
ON_VERCEL = bool(os.environ.get("VERCEL"))
USE_SQLITE = os.environ.get("USE_SQLITE", str(not ON_VERCEL)).lower() in ("true", "1", "yes")
ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "*").split(",")
if ON_VERCEL:
    # Vercel terminates HTTPS and sets this header itself. Needed for CSRF checks and https:// callback URLs.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ---------------------------
# APPLICATIONS
# ---------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",

    # Your apps
    'core',
    'inventory',
    'customers',
    'employee',
    'sales',
    'analytics',
]

# ---------------------------
# MIDDLEWARE
# ---------------------------
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "shooties_pos.urls"

# ---------------------------
# TEMPLATES
# ---------------------------
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "OPTIONS": {
            "loaders": [("core.web_v1.Loader", [
                ("core.web_v1.OldTemplates", [BASE_DIR / "templates" / "legacy" / "v1"]),
                "django.template.loaders.filesystem.Loader",
                "django.template.loaders.app_directories.Loader",
            ])],
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.navigation.shell",
            ],
        },
    },
]

WSGI_APPLICATION = "shooties_pos.wsgi.application"

# ---------------------------
# DATABASE
# ---------------------------
if DEBUG or USE_SQLITE:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("DB_NAME"),
            "USER": os.environ.get("DB_USER"),
            "PASSWORD": os.environ.get("DB_PASSWORD"),
            "HOST": os.environ.get("DB_HOST", "localhost"),
            "PORT": os.environ.get("DB_PORT", "5432"),
            "OPTIONS": {
                "sslmode": "require",
            },
        }
    }

# ---------------------------
# PASSWORD VALIDATION
# ---------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------
# INTERNATIONALIZATION
# ---------------------------
LANGUAGE_CODE = "id"
TIME_ZONE = "Asia/Jakarta"
USE_I18N = True
USE_TZ = True

# ---------------------------
# STATIC FILES
# ---------------------------
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles_build" / "static"
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"

# ---------------------------
# MEDIA FILES
# ---------------------------
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# ---------------------------
# DEFAULT PK
# ---------------------------
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------
# AUTH
# ---------------------------
AUTH_USER_MODEL = "core.User"
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/pos/"
LOGOUT_REDIRECT_URL = "/login/"
