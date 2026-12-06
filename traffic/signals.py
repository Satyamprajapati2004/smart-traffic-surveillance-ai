from django.contrib.auth import get_user_model
from django.db.backends.signals import connection_created
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import ROLE_ADMIN, ROLE_OPERATOR, UserProfile


@receiver(post_save, sender=get_user_model())
def create_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.get_or_create(user=instance, defaults={
            "role": ROLE_ADMIN if instance.is_superuser else ROLE_OPERATOR})


@receiver(connection_created)
def sqlite_pragmas(sender, connection, **kwargs):
    """WAL mode lets the web server read while live-camera threads write (avoids 'database is locked')."""
    if connection.vendor == "sqlite":
        cur = connection.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA synchronous=NORMAL;")
