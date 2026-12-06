from django.urls import reverse

from .base import BaseCase


class AuthTests(BaseCase):
    def test_login_required_redirects(self):
        for name in ("dashboard", "surveillance", "violations", "anpr", "analytics", "camera_list", "evidence"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn("/accounts/login/", r["Location"])

    def test_login_page_and_login(self):
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)
        r = self.client.post(reverse("login"), {"username": "admin1", "password": "pass-12345-Xy"})
        self.assertRedirects(r, reverse("dashboard"), fetch_redirect_response=False)
        bad = self.client.post(reverse("login"), {"username": "admin1", "password": "wrong"})
        self.assertContains(bad, "Invalid username or password")

    def test_profiles_created_with_roles(self):
        self.assertEqual(self.admin.profile.role, "admin")
        self.assertEqual(self.operator.profile.role, "operator")

    def test_operator_blocked_from_admin_pages(self):
        self.login(self.operator)
        for name in ("user_list", "system_settings", "system_logs", "camera_add"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)

    def test_admin_can_open_admin_pages(self):
        self.login(self.admin)
        for name in ("user_list", "system_settings", "system_logs", "camera_add", "dashboard", "live", "webcam",
                     "camera_list", "vehicles", "tracking", "anpr", "violations", "evidence", "analytics", "surveillance"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_user_management(self):
        self.login(self.admin)
        r = self.client.post(reverse("user_add"), {"username": "newop", "password1": "Str0ng-pass-99x", "password2": "Str0ng-pass-99x",
                                                   "role": "operator", "email": "n@example.com"})
        self.assertRedirects(r, reverse("user_list"), fetch_redirect_response=False)
        from django.contrib.auth import get_user_model
        u = get_user_model().objects.get(username="newop")
        self.assertEqual(u.profile.role, "operator")
        r = self.client.post(reverse("user_edit", args=[u.pk]), {"email": "n@example.com", "role": "admin", "is_active": "on"})
        u.profile.refresh_from_db()
        self.assertEqual(u.profile.role, "admin")
        # an admin cannot demote/deactivate themselves
        r = self.client.post(reverse("user_edit", args=[self.admin.pk]), {"role": "operator", "email": "", "is_active": "on"})
        self.admin.profile.refresh_from_db()
        self.assertEqual(self.admin.profile.role, "admin")

    def test_settings_validation(self):
        self.login(self.admin)
        bad = self.client.post(reverse("system_settings"), {"confidence": "5", "frame_stride": "1", "max_frame_width": "960",
                                                            "detection_interval_s": "1", "max_live_cameras": "2",
                                                            "live_target_fps": "12", "ocr_min_confidence": "0.3"})
        self.assertContains(bad, "Must be between")
        ok = self.client.post(reverse("system_settings"), {"confidence": "0.5", "frame_stride": "2", "max_frame_width": "800",
                                                           "detection_interval_s": "1", "max_live_cameras": "3",
                                                           "live_target_fps": "10", "ocr_min_confidence": "0.4"})
        self.assertEqual(ok.status_code, 302)
        from traffic.services.settings_store import get_setting
        self.assertEqual(get_setting("frame_stride"), 2)
        self.assertAlmostEqual(get_setting("confidence"), 0.5)
