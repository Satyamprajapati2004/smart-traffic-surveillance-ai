from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from traffic.models import Camera, ROLE_ADMIN, ROLE_OPERATOR, UserProfile
from traffic.services.config_builder import default_camera_config


class Command(BaseCommand):
    help = ("Create demo accounts and camera CONFIGURATION records. It never inserts detections, plates or violations: "
            "all analytics data must come from real processing of video/camera input.")

    def add_arguments(self, parser):
        parser.add_argument("--password", default="ChangeMe!12345", help="password for the demo accounts")

    def handle(self, *a, **o):
        User = get_user_model()
        for name, role in (("demo_admin", ROLE_ADMIN), ("demo_operator", ROLE_OPERATOR)):
            u, created = User.objects.get_or_create(username=name, defaults={"is_staff": role == ROLE_ADMIN})
            if created:
                u.set_password(o["password"])
                u.save()
            UserProfile.objects.update_or_create(user=u, defaults={"role": role})
            self.stdout.write(f"{'created' if created else 'exists '} {name} ({role})")
        cfg = default_camera_config()
        Camera.objects.get_or_create(name="Demo - Local webcam", defaults={
            "source_type": "webcam", "webcam_index": 0, "location": "This computer", "config": cfg})
        cam, created = Camera.objects.get_or_create(name="Demo - Example RTSP camera (edit me)", defaults={
            "source_type": "rtsp", "stream_url": "rtsp://192.168.1.100:554/stream1", "location": "Junction A",
            "enabled": False, "config": cfg})
        self.stdout.write("Camera records ready. The example RTSP camera is disabled until you enter real details.")
        self.stdout.write("Change the demo passwords before any real use.")
