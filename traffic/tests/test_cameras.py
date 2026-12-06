import json

from django.urls import reverse

from traffic.models import Camera, SystemLog
from .base import BaseCase


class CameraSecurityTests(BaseCase):
    URL = "rtsp://cctvuser:Sup3rSecret@192.168.1.50:554/live/ch1"

    def make(self):
        c = Camera(name="Gate", source_type="rtsp")
        c.set_credentials(self.URL)
        c.save()
        return c

    def test_credentials_split_and_encrypted(self):
        c = self.make()
        c.refresh_from_db()
        self.assertEqual(c.stream_url, "rtsp://192.168.1.50:554/live/ch1")
        self.assertEqual(c.username, "cctvuser")
        self.assertNotIn("Sup3rSecret", c.password_enc)
        self.assertNotIn("Sup3rSecret", c.masked_url)
        self.assertIn("cctvuser:Sup3rSecret@", c.build_stream_url())

    def test_password_never_rendered(self):
        c = self.make()
        self.login(self.admin)
        for name, args in (("camera_list", []), ("camera_detail", [c.pk]), ("camera_edit", [c.pk]), ("live", [])):
            body = self.client.get(reverse(name, args=args)).content.decode()
            self.assertNotIn("Sup3rSecret", body, name)
            self.assertNotIn(c.password_enc, body, name)

    def test_add_camera_form(self):
        self.login(self.admin)
        cfg = {"counting_lines": [{"name": "A", "points": [[0.1, 0.5], [0.9, 0.5]]}]}
        r = self.client.post(reverse("camera_add"), {"name": "North", "location": "Jn 1", "source_type": "rtsp", "rtsp_url": self.URL,
                                                     "username": "", "password": "", "webcam_index": "0", "enabled": "on",
                                                     "config_json": json.dumps(cfg)})
        self.assertEqual(r.status_code, 302)
        cam = Camera.objects.get(name="North")
        self.assertEqual(cam.username, "cctvuser")
        self.assertTrue(cam.has_password)
        self.assertEqual(cam.config["counting_lines"][0]["name"], "A")

    def test_validation_errors(self):
        self.login(self.admin)
        base = {"name": "X", "source_type": "rtsp", "rtsp_url": "rtsp://10.0.0.1/s", "webcam_index": "0", "enabled": "on"}
        r = self.client.post(reverse("camera_add"), {**base, "config_json": "{not json"})
        self.assertContains(r, "Invalid JSON")
        r = self.client.post(reverse("camera_add"), {**base, "config_json": json.dumps({"counting_lines": [{"points": [[0, 0]]}]})})
        self.assertContains(r, "counting_lines[0]")
        r = self.client.post(reverse("camera_add"), {**base, "rtsp_url": "ftp://x", "config_json": "{}"})
        self.assertContains(r, "must start with rtsp")
        r = self.client.post(reverse("camera_add"), {**base, "rtsp_url": "", "config_json": "{}"})
        self.assertContains(r, "RTSP URL is required")
        self.assertEqual(Camera.objects.count(), 0)

    def test_duplicate_name_rejected(self):
        self.make()
        self.login(self.admin)
        r = self.client.post(reverse("camera_add"), {"name": "gate", "source_type": "rtsp", "rtsp_url": "rtsp://1.1.1.1/x",
                                                     "webcam_index": "0", "config_json": "{}"})
        self.assertContains(r, "already exists")

    def test_operator_cannot_edit_or_delete(self):
        c = self.make()
        self.login(self.operator)
        self.assertEqual(self.client.get(reverse("camera_edit", args=[c.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("camera_delete", args=[c.pk])).status_code, 403)
        self.assertTrue(Camera.objects.filter(pk=c.pk).exists())

    def test_start_without_model_gives_clear_error(self):
        c = self.make()
        self.login(self.operator)
        r = self.client.post(reverse("camera_start", args=[c.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 400)
        self.assertIn("AI model unavailable", r.json()["message"])
        self.assertNotIn("Sup3rSecret", r.content.decode())
        c.refresh_from_db()
        self.assertEqual(c.status, "error")

    def test_disabled_camera_cannot_start(self):
        c = self.make()
        c.enabled = False
        c.save()
        self.login(self.operator)
        r = self.client.post(reverse("camera_start", args=[c.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 400)
        self.assertIn("disabled", r.json()["message"])

    def test_unreachable_stream_connection_test_is_safe(self):
        c = Camera(name="Dead", source_type="rtsp")
        c.set_credentials("rtsp://u:TOPSECRET@127.0.0.1:9/none")
        c.save()
        self.login(self.admin)
        r = self.client.post(reverse("camera_test", args=[c.pk]))
        self.assertFalse(r.json()["ok"])
        self.assertNotIn("TOPSECRET", r.content.decode())
        self.assertTrue(SystemLog.objects.filter(camera=c).exists())

    def test_stream_404_when_not_running(self):
        c = self.make()
        self.login(self.operator)
        self.assertEqual(self.client.get(reverse("mjpeg_stream", args=[c.pk])).status_code, 404)

    def test_webcam_probe_endpoint_never_crashes(self):
        self.login(self.operator)
        r = self.client.get(reverse("api_webcams"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("cameras", r.json())


class SignalApiTests(BaseCase):
    def test_signal_requires_auth(self):
        c = Camera.objects.create(name="S", source_type="rtsp", stream_url="rtsp://1.1.1.1/x")
        r = self.client.post(reverse("api_signal", args=[c.pk]), data='{"state":"red"}', content_type="application/json")
        self.assertEqual(r.status_code, 401)

    def test_signal_with_api_key_but_camera_not_running(self):
        from django.test import override_settings
        c = Camera.objects.create(name="S", source_type="rtsp", stream_url="rtsp://1.1.1.1/x")
        with override_settings(SIGNAL_API_KEY="k123"):
            r = self.client.post(reverse("api_signal", args=[c.pk]), data='{"state":"red"}', content_type="application/json",
                                 HTTP_X_API_KEY="k123")
            self.assertEqual(r.status_code, 409)
            bad = self.client.post(reverse("api_signal", args=[c.pk]), data="{}", content_type="application/json", HTTP_X_API_KEY="nope")
            self.assertEqual(bad.status_code, 401)
