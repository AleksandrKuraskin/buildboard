"""
Base Django settings for the BuildBoard project.

Shared across all environments. Environment-specific overrides live in
`dev.py` and `production.py`.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent.parent

load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")

DEBUG = False

ALLOWED_HOSTS: list[str] = []


# Application definition

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "corsheaders",
]

LOCAL_APPS = [
    "core",
    "accounts",
    "parts",
    "builds",
    "forum",
    "moderation",
    "notifications",
    "calculator",
    "agents",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

AUTH_USER_MODEL = "accounts.User"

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
ASGI_APPLICATION = "config.asgi.application"


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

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


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# Static and media files
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Django REST Framework
# https://www.django-rest-framework.org/api-guide/settings/

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
}


# CORS
# https://github.com/adamchainz/django-cors-headers

CORS_ALLOW_CREDENTIALS = True


# AI Agents / Google Gemini API Configuration (`google-genai` SDK)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "") or os.environ.get("GOOGLE_API_KEY", "")
GEMINI_DEFAULT_MODEL = os.environ.get("GEMINI_DEFAULT_MODEL", "gemini-3.8-flash")
GEMINI_TIMEOUT_SECONDS = int(os.environ.get("GEMINI_TIMEOUT_SECONDS", "90"))
GEMINI_CALCULATOR_TIMEOUT_SECONDS = int(
    os.environ.get("GEMINI_CALCULATOR_TIMEOUT_SECONDS", "180")
)
GEMINI_TIMEOUTS = {
    "calculator": GEMINI_CALCULATOR_TIMEOUT_SECONDS,
}
GEMINI_CALCULATOR_INCLUDE_THOUGHTS = (
    os.environ.get("GEMINI_CALCULATOR_INCLUDE_THOUGHTS", "True").lower() == "true"
)
GEMINI_CALCULATOR_THINKING_LEVEL = (
    os.environ.get("GEMINI_CALCULATOR_THINKING_LEVEL", "LOW").strip().upper()
)

# Per-agent model selection tailored to latency, cost, and reasoning requirements:
# - gemini-3.5-flash-lite: ultra-fast, low-cost classification & simple tool calls
# - gemini-3.8-flash: balanced agentic workhorse for multi-step workflows & moderation
# - gemini-4-carbon: frontier reasoning for complex multi-constraint PC build optimization
GEMINI_MODELS = {
    "filtration": os.environ.get("GEMINI_MODEL_FILTRATION", "gemini-3.5-flash-lite"),
    "notification": os.environ.get("GEMINI_MODEL_NOTIFICATION", "gemini-3.5-flash-lite"),
    "reflink": os.environ.get("GEMINI_MODEL_REFLINK", "gemini-3.5-flash-lite"),
    "parts_normalize": os.environ.get("GEMINI_MODEL_PARTS_NORMALIZE", "gemini-3.5-flash-lite"),
    "parts_dedup": os.environ.get("GEMINI_MODEL_PARTS_DEDUP", "gemini-3.5-flash-lite"),
    "parts_fetch": os.environ.get("GEMINI_MODEL_PARTS_FETCH", "gemini-3.8-flash"),
    "moderation": os.environ.get("GEMINI_MODEL_MODERATION", "gemini-3.8-flash"),
    "calculator": os.environ.get("GEMINI_MODEL_CALCULATOR", "gemini-4-carbon"),
}


# Parts Fetch Agent background scheduler & DOM crawler configuration

PARTS_FETCH_AUTO_START = os.environ.get("PARTS_FETCH_AUTO_START", "True").lower() == "true"
PARTS_FETCH_INTERVAL_SECONDS = int(os.environ.get("PARTS_FETCH_INTERVAL_SECONDS", "3600"))
PARTS_FETCH_STARTUP_DELAY_SECONDS = int(os.environ.get("PARTS_FETCH_STARTUP_DELAY_SECONDS", "5"))
PARTS_FETCH_MAX_PAGES = int(os.environ.get("PARTS_FETCH_MAX_PAGES", "2"))
PARTS_FETCH_REQUEST_TIMEOUT = int(os.environ.get("PARTS_FETCH_REQUEST_TIMEOUT", "20"))
PARTS_FETCH_REQUEST_DELAY = float(os.environ.get("PARTS_FETCH_REQUEST_DELAY", "0.5"))
PARTS_FETCH_LOCK_FILE = os.environ.get("PARTS_FETCH_LOCK_FILE", "/tmp/buildboard_parts_fetch.lock")
PARTS_FETCH_LLM_NORMALIZE = os.environ.get("PARTS_FETCH_LLM_NORMALIZE", "True").lower() == "true"
PARTS_FETCH_LLM_DEDUP = os.environ.get("PARTS_FETCH_LLM_DEDUP", "True").lower() == "true"
PARTS_FETCH_DETAILS = os.environ.get("PARTS_FETCH_DETAILS", "True").lower() == "true"
PARTS_FETCH_DETAIL_LIMIT = int(os.environ.get("PARTS_FETCH_DETAIL_LIMIT", "40"))
PARTS_FETCH_BENCHMARKS = os.environ.get("PARTS_FETCH_BENCHMARKS", "True").lower() == "true"
PARTS_BENCHMARK_CACHE_FILE = os.environ.get(
    "PARTS_BENCHMARK_CACHE_FILE", "/tmp/buildboard_benchmarks_cache.json"
)
PARTS_FETCH_GENERATE_SUMMARIES = (
    os.environ.get("PARTS_FETCH_GENERATE_SUMMARIES", "False").lower() == "true"
)
PARTS_FETCH_MAX_CONCURRENCY = int(os.environ.get("PARTS_FETCH_MAX_CONCURRENCY", "4"))
