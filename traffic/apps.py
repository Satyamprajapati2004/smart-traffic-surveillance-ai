from django.apps import AppConfig


class TrafficConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "traffic"

    def ready(self):
        from . import signals  # noqa: F401  (profile auto-creation, SQLite WAL pragma)
