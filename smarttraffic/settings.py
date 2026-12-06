"""Django settings. All secrets/paths come from environment variables or a local .env file."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE per line) so Windows users need no extra packages."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env(BASE_DIR / ".env")


def env_bool(name, default=False):
    return os.environ.get(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-this-secret-key")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "traffic.apps.TrafficConfig",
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
ROOT_URLCONF = "smarttraffic.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.debug", "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages",
        "traffic.context_processors.globals",
    ]},
}]
WSGI_APPLICATION = "smarttraffic.wsgi.application"

# ---- Database: SQLite by default; set DB_ENGINE=postgres (+ POSTGRES_*) for multi-camera deployments.
if os.environ.get("DB_ENGINE", "sqlite").lower() in ("postgres", "postgresql"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "smarttraffic"),
        "USER": os.environ.get("POSTGRES_USER", "postgres"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3",
                             "OPTIONS": {"timeout": 30}}}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "en-us"
TIME_ZONE = os.environ.get("DJANGO_TIME_ZONE", "Asia/Kolkata")
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"] if (BASE_DIR / "static").exists() else []
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# ---- AI configuration (see docs/AI_MODEL_SETUP.md)
TRAFFIC_MODEL_PATH = os.environ.get("TRAFFIC_MODEL_PATH", "yolov8n.pt")
PLATE_MODEL_PATH = os.environ.get("PLATE_MODEL_PATH", "")
HELMET_MODEL_PATH = os.environ.get("HELMET_MODEL_PATH", "")
SEATBELT_MODEL_PATH = os.environ.get("SEATBELT_MODEL_PATH", "")
OCR_ENGINE = os.environ.get("OCR_ENGINE", "easyocr")
DETECTOR_BACKEND = os.environ.get("DETECTOR_BACKEND", "yolo-bytetrack")
TRAFFIC_CONFIDENCE = float(os.environ.get("TRAFFIC_CONFIDENCE", "0.35"))
TRAFFIC_DEVICE = os.environ.get("TRAFFIC_DEVICE", "")          # "" = auto, "cpu", "0" = first GPU
MAX_UPLOAD_SIZE = int(os.environ.get("MAX_UPLOAD_MB", "500")) * 1024 * 1024
ALLOWED_VIDEO_EXTENSIONS = (".mp4", ".avi", ".mov", ".mkv", ".m4v", ".wmv", ".webm")
MAX_LIVE_CAMERAS = int(os.environ.get("MAX_LIVE_CAMERAS", "2"))
LIVE_TARGET_FPS = float(os.environ.get("LIVE_TARGET_FPS", "12"))
SIGNAL_API_KEY = os.environ.get("SIGNAL_API_KEY", "")           # for POST /api/cameras/<id>/signal|speed/

# ---- Background processing (Celery + Redis). USE_CELERY=0 -> jobs run in a background thread instead.
USE_CELERY = env_bool("USE_CELERY", False)
CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")
CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", "redis://127.0.0.1:6379/1")
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = int(os.environ.get("CELERY_TASK_TIME_LIMIT", str(6 * 3600)))
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# ---- Camera credential encryption (Fernet). Defaults to a key derived from SECRET_KEY.
CAMERA_ENCRYPTION_KEY = os.environ.get("CAMERA_ENCRYPTION_KEY", "")

LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(exist_ok=True)
LOGGING = {
    "version": 1, "disable_existing_loggers": False,
    "formatters": {"std": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "std"},
        "file": {"class": "logging.handlers.RotatingFileHandler", "filename": str(LOGS_DIR / "smarttraffic.log"),
                 "maxBytes": 5_000_000, "backupCount": 3, "formatter": "std", "encoding": "utf-8"},
    },
    "loggers": {"traffic": {"handlers": ["console", "file"], "level": os.environ.get("LOG_LEVEL", "INFO")}},
}
