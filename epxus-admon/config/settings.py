import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("EPXUS_ADMON_SECRET_KEY", "local-development-only")
DEBUG = os.environ.get("EPXUS_ADMON_DEBUG", "False").lower() == "true"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get(
        "EPXUS_ADMON_ALLOWED_HOSTS", "localhost,127.0.0.1,epxus-admon,host.docker.internal"
    ).split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "commerce",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "commerce.middleware.TenantResolutionMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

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
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("EPXUS_ADMON_DB", BASE_DIR / "data" / "db.sqlite3"),
    }
}

AUTH_PASSWORD_VALIDATORS = []
LANGUAGE_CODE = "es-mx"
TIME_ZONE = "America/Mexico_City"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

SALEOR_REQUEST_TIMEOUT_SECONDS = float(
    os.environ.get("SALEOR_REQUEST_TIMEOUT_SECONDS", "10")
)
ALLOW_TENANT_HEADER = os.environ.get("EPXUS_ALLOW_TENANT_HEADER", "False").lower() == "true"
CHECKOUT_TOKEN_MAX_AGE = int(os.environ.get("EPXUS_CHECKOUT_TOKEN_MAX_AGE", "86400"))
CUSTOMER_TOKEN_MAX_AGE = int(os.environ.get("EPXUS_CUSTOMER_TOKEN_MAX_AGE", "2592000"))
SALEOR_WEBHOOK_SECRET = os.environ.get("SALEOR_WEBHOOK_SECRET", "")

