import os
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("APP_SECRET", "")
if len(SECRET_KEY) < 32:
    raise ImproperlyConfigured("Configura APP_SECRET con un secreto de al menos 32 caracteres.")
DEBUG = False
ALLOWED_HOSTS = os.getenv("APP_HOSTS", "localhost,127.0.0.1").split(",")
ROOT_URLCONF = "observatorio.urls"
WSGI_APPLICATION = "observatorio.wsgi.application"
INSTALLED_APPS = ["django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
                  "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles", "observatorio"]
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware", "django.contrib.sessions.middleware.SessionMiddleware",
              "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware",
              "django.contrib.auth.middleware.AuthenticationMiddleware", "django.contrib.messages.middleware.MessageMiddleware",
              "django.middleware.clickjacking.XFrameOptionsMiddleware"]
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [BASE_DIR / "observatorio" / "templates"], "APP_DIRS": True,
              "OPTIONS": {"context_processors": ["django.template.context_processors.request",
                          "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages"]}}]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": os.getenv("SQLITE_PATH", BASE_DIR / "pilot.sqlite3")}}
if os.getenv("PGDATABASE"):
    DATABASES = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": os.environ["PGDATABASE"]}}
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "es"
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "private" / "static"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_REDIRECT_URL = "/panel/"
LOGOUT_REDIRECT_URL = "/"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = os.getenv("HTTPS_ONLY") == "1"
SECURE_SSL_REDIRECT = SESSION_COOKIE_SECURE
SUBSCRIPTION_PRICE = os.getenv("SUBSCRIPTION_PRICE", "Precio pendiente de publicación")
AUTH_PASSWORD_VALIDATORS = [{"NAME": "django.contrib.auth.password_validation." + name} for name in
                            ("MinimumLengthValidator", "CommonPasswordValidator", "UserAttributeSimilarityValidator")]
