import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "Set SECRET_KEY in the project .env file before starting Django."
    )

DEBUG = os.getenv("DEBUG", "False").lower() in {"1", "true", "yes"}
VERCEL = os.getenv("VERCEL") == "1"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
for vercel_host_variable in (
    "VERCEL_URL",
    "VERCEL_BRANCH_URL",
    "VERCEL_PROJECT_PRODUCTION_URL",
):
    vercel_host = os.getenv(vercel_host_variable)
    if vercel_host:
        ALLOWED_HOSTS.append(vercel_host)
        CSRF_TRUSTED_ORIGINS.append(f"https://{vercel_host}")
ALLOWED_HOSTS = list(dict.fromkeys(ALLOWED_HOSTS))
CSRF_TRUSTED_ORIGINS = list(dict.fromkeys(CSRF_TRUSTED_ORIGINS))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts.apps.AccountsConfig",
    "vehicles.apps.VehiclesConfig",
    "parking.apps.ParkingConfig",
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
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DB_ENGINE = os.getenv("DB_ENGINE", "postgresql")
if VERCEL:
    required_database_settings = (
        "DB_NAME",
        "DB_USER",
        "DB_PASSWORD",
        "DB_HOST",
        "DB_PORT",
        "DB_SSLMODE",
    )
    missing_database_settings = [
        setting
        for setting in required_database_settings
        if not os.getenv(setting)
    ]
    if missing_database_settings:
        raise ImproperlyConfigured(
            "Set the following Vercel database environment variables: "
            + ", ".join(missing_database_settings)
        )
    if DB_ENGINE == "sqlite3":
        raise ImproperlyConfigured(
            "Vercel deployments require PostgreSQL; SQLite storage is ephemeral."
        )

if DB_ENGINE == "sqlite3":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / os.getenv("DB_NAME", "db.sqlite3"),
        }
    }
else:
    database_options = (
        {"sslmode": os.environ["DB_SSLMODE"]}
        if os.getenv("DB_SSLMODE")
        else {}
    )
    if os.getenv("DB_PORT") == "6543":
        database_options["prepare_threshold"] = None

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "parkme"),
            "USER": os.getenv("DB_USER", "postgres"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "localhost"),
            "PORT": os.getenv("DB_PORT", "5432"),
            "CONN_MAX_AGE": int(
                os.getenv("DB_CONN_MAX_AGE", "0" if VERCEL else "60")
            ),
            "OPTIONS": database_options,
        }
    }

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET")
SUPABASE_STORAGE_ENDPOINT_URL = os.getenv("SUPABASE_STORAGE_ENDPOINT_URL")
SUPABASE_STORAGE_REGION = os.getenv("SUPABASE_STORAGE_REGION")
SUPABASE_STORAGE_ACCESS_KEY_ID = os.getenv("SUPABASE_STORAGE_ACCESS_KEY_ID")
SUPABASE_STORAGE_SECRET_ACCESS_KEY = os.getenv(
    "SUPABASE_STORAGE_SECRET_ACCESS_KEY"
)

storage_settings = {
    "SUPABASE_STORAGE_BUCKET": SUPABASE_STORAGE_BUCKET,
    "SUPABASE_STORAGE_ENDPOINT_URL": SUPABASE_STORAGE_ENDPOINT_URL,
    "SUPABASE_STORAGE_REGION": SUPABASE_STORAGE_REGION,
    "SUPABASE_STORAGE_ACCESS_KEY_ID": SUPABASE_STORAGE_ACCESS_KEY_ID,
    "SUPABASE_STORAGE_SECRET_ACCESS_KEY": SUPABASE_STORAGE_SECRET_ACCESS_KEY,
}
configured_storage_settings = [
    setting for setting, value in storage_settings.items() if value
]
missing_storage_settings = [
    setting for setting, value in storage_settings.items() if not value
]
if configured_storage_settings and missing_storage_settings:
    raise ImproperlyConfigured(
        "Supabase Storage configuration is incomplete. Set: "
        + ", ".join(missing_storage_settings)
    )
if VERCEL and missing_storage_settings:
    raise ImproperlyConfigured(
        "Vercel uses ephemeral filesystems. Configure durable Supabase Storage "
        "by setting: "
        + ", ".join(missing_storage_settings)
    )

if configured_storage_settings:
    default_storage = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "access_key": SUPABASE_STORAGE_ACCESS_KEY_ID,
            "secret_key": SUPABASE_STORAGE_SECRET_ACCESS_KEY,
            "bucket_name": SUPABASE_STORAGE_BUCKET,
            "endpoint_url": SUPABASE_STORAGE_ENDPOINT_URL,
            "region_name": SUPABASE_STORAGE_REGION,
            "addressing_style": "path",
            "signature_version": "s3v4",
            "default_acl": None,
            "file_overwrite": False,
            "querystring_auth": True,
        },
    }
else:
    default_storage = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    }

STORAGES = {
    "default": default_storage,
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:dashboard"
LOGOUT_REDIRECT_URL = "home"

SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_SSL_REDIRECT = os.getenv(
    "SECURE_SSL_REDIRECT", "true" if VERCEL and not DEBUG else "false"
).lower() in {"1", "true", "yes"}
if VERCEL:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS", "0"))
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
