"""Configuración de LabStock Manager. Todo valor sensible proviene de variables de entorno."""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return str(env(name, str(default))).lower() in ("1", "true", "yes", "on")


def env_list(name, default=""):
    return [v.strip() for v in env(name, default).split(",") if v.strip()]


ENVIRONMENT = env("LABSTOCK_ENV", "development")
DEBUG = env_bool("DJANGO_DEBUG", ENVIRONMENT != "production")

SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if ENVIRONMENT == "production":
        raise ImproperlyConfigured("DJANGO_SECRET_KEY es obligatoria en producción.")
    SECRET_KEY = "dev-only-insecure-key-not-for-production"

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "apps.core",
    "apps.accounts",
    "apps.catalog",
    "apps.inventory",
    "apps.purchasing",
    "apps.reports",
    "apps.custom",
    "apps.receiving",
    "apps.samples",
    "apps.organization",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "labstock"),
        "USER": env("POSTGRES_USER", "labstock"),
        "PASSWORD": env("POSTGRES_PASSWORD", "labstock_dev" if ENVIRONMENT != "production" else None),
        "HOST": env("POSTGRES_HOST", "127.0.0.1"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

REDIS_URL = env("REDIS_URL", "")
if REDIS_URL:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_BROKER_URL = REDIS_URL or "memory://"
CELERY_TIMEZONE = env("TZ", "America/Santiago")
BACKUP_DIR = env("BACKUP_DIR", str(BASE_DIR / "backups"))
BACKUP_PASSPHRASE = env("BACKUP_PASSPHRASE", "")
BACKUP_OFFSITE_PATH = env("BACKUP_OFFSITE_PATH", "")
BACKUP_HOUR = int(env("BACKUP_HOUR", "2"))  # hora local del respaldo automático diario; -1 lo desactiva
CELERY_BEAT_SCHEDULE = {
    "generar-alertas": {"task": "apps.inventory.tasks.generate_alerts_task", "schedule": 3600.0},
}
from celery.schedules import crontab  # noqa: E402

# Correos (alertas, resúmenes, informes programados): cada hora, a los 5 minutos.
CELERY_BEAT_SCHEDULE["correo-cada-hora"] = {"task": "apps.core.tasks.hourly_email", "schedule": crontab(minute=5)}
# Automatizaciones programadas (diarias, semanales, umbrales de stock y vencimientos): cada hora.
CELERY_BEAT_SCHEDULE["automatizaciones"] = {"task": "apps.custom.tasks.run_automations", "schedule": crontab(minute=15)}
# Cola de correo (reintentos) cada minuto y recordatorios de solicitudes de compra cada 15 minutos.
CELERY_BEAT_SCHEDULE["abastecimiento"] = {"task": "apps.inventory.tasks.supply_tick", "schedule": crontab()}
CELERY_BEAT_SCHEDULE["cola-de-correo"] = {"task": "apps.core.tasks.process_email_queue", "schedule": crontab()}
CELERY_BEAT_SCHEDULE["recordatorios-compras"] = {"task": "apps.purchasing.tasks.purchase_reminders",
                                                 "schedule": crontab(minute="*/15")}
# Primer intento de envío en el mismo proceso (sin worker). En producción lo hace el worker de Celery.
EMAIL_QUEUE_SYNC = env_bool("EMAIL_QUEUE_SYNC", False)
if BACKUP_HOUR >= 0:
    CELERY_BEAT_SCHEDULE["respaldo-diario"] = {"task": "apps.core.tasks.scheduled_backup",
                                               "schedule": crontab(hour=BACKUP_HOUR, minute=0)}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": int(env("PASSWORD_MIN_LENGTH", "10"))},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-cl"
TIME_ZONE = env("TZ", "America/Santiago")
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", str(BASE_DIR / "media")))

# --- Sesiones y seguridad ---
SESSION_COOKIE_AGE = int(env("SESSION_IDLE_MINUTES", "30")) * 60  # cierre por inactividad
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
USE_HTTPS = env_bool("USE_HTTPS", ENVIRONMENT == "production")
SESSION_COOKIE_SECURE = USE_HTTPS
CSRF_COOKIE_SECURE = USE_HTTPS
if USE_HTTPS:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 31536000
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

LOGIN_MAX_ATTEMPTS = int(env("LOGIN_MAX_ATTEMPTS", "5"))
LOGIN_LOCKOUT_MINUTES = int(env("LOGIN_LOCKOUT_MINUTES", "15"))

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.accounts.tokens.ApiTokenAuthentication",
                                       "rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["apps.accounts.permissions.HasModulePermission"],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
        "apps.custom.fields.CustomFieldFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "apps.core.exceptions.exception_handler",
    "COERCE_DECIMAL_TO_STRING": True,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "LabStock Manager API",
    "DESCRIPTION": "API REST de gestión de inventario de reactivos e insumos de laboratorio clínico.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["apps.accounts.permissions.HasModulePermission"],
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}

APP_VERSION = "2.0.1"
