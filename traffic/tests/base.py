import os
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from tests_core.helpers import make_traffic_video

User = get_user_model()
_MEDIA = tempfile.mkdtemp(prefix="stai_media_")


def tearDownModule():  # pragma: no cover
    shutil.rmtree(_MEDIA, ignore_errors=True)


@override_settings(MEDIA_ROOT=_MEDIA, USE_CELERY=False, TRAFFIC_MODEL_PATH="models/does_not_exist.pt", PLATE_MODEL_PATH="")
class BaseCase(TestCase):
    """Shared fixtures: an administrator, an operator and a synthetic test video."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin1", "a@example.com", "pass-12345-Xy")
        cls.operator = User.objects.create_user("op1", "o@example.com", "pass-12345-Xy")
        cls.video_path = make_traffic_video(os.path.join(tempfile.mkdtemp(prefix="stai_vid_"), "t.mp4"), frames=150)

    def login(self, user):
        self.client.force_login(user)

    # motion-detector configuration so the real pipeline runs without model weights
    MOTION_CFG = {"detector_backend": "motion", "max_frame_width": 640,
                  "counting_lines": [{"name": "main", "points": [[0, .5], [1, .5]]}],
                  "lanes": [{"name": "left", "polygon": [[0, 0], [.5, 0], [.5, 1], [0, 1]]},
                            {"name": "right", "polygon": [[.5, 0], [1, 0], [1, 1], [.5, 1]]}],
                  "violations": {"restricted_zone": {"enabled": True, "polygon": [[.2, .3], [.6, .3], [.6, .8], [.2, .8]],
                                                     "min_frames": 4}}}
