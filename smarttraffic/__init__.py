"""SmartTraffic AI project package. Celery is optional: the app also runs without it (USE_CELERY=0)."""
try:  # pragma: no cover - import guard so the project works without Celery installed
    from .celery import app as celery_app
    __all__ = ("celery_app",)
except Exception:  # ImportError when celery is missing
    celery_app = None
    __all__ = ()
