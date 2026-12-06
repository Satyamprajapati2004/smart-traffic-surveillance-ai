"""Integration tests: upload -> background job -> database -> review -> reports.

The real OpenCV pipeline runs on a synthetic video using the diagnostic 'motion' detector (no YOLO weights needed),
so these tests exercise Django persistence, evidence generation, counting and review - not YOLO accuracy.
"""
import json
import os
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from traffic.models import (AnalyticsRecord, CountingEvent, Evidence, PlateRecord, TrackingSession, VehicleDetection,
                            VehicleTrack, VideoJob, Violation)
from traffic.services.jobs import process_job, reap_stale_jobs
from .base import BaseCase


def run_sync(job):
    process_job(job.pk)
    return "thread"


class VideoUploadTests(BaseCase):
    def upload(self, data=None, name="traffic.mp4", cfg=None, **extra):
        data = data if data is not None else open(self.video_path, "rb").read()
        payload = {"title": "Test run", "video": SimpleUploadedFile(name, data, content_type="video/mp4"),
                   "config_override": json.dumps(cfg if cfg is not None else self.MOTION_CFG), **extra}
        with mock.patch("traffic.views.jobs.enqueue_job", side_effect=run_sync):
            return self.client.post(reverse("surveillance"), payload)

    def test_full_workflow(self):
        self.login(self.operator)
        r = self.upload()
        job = VideoJob.objects.get()
        self.assertRedirects(r, reverse("job_detail", args=[job.pk]), fetch_redirect_response=False)
        self.assertEqual(job.status, "completed", job.error_message)
        self.assertEqual(job.progress, 100)
        self.assertTrue(job.annotated_video and os.path.exists(job.annotated_video.path))
        sess = TrackingSession.objects.get(job=job)
        self.assertEqual(sess.status, "completed")
        self.assertEqual(VehicleTrack.objects.filter(session=sess).count(), 2)
        self.assertEqual(CountingEvent.objects.filter(session=sess, direction="in").count(), 1)
        self.assertEqual(CountingEvent.objects.filter(session=sess, direction="out").count(), 1)
        self.assertGreater(VehicleDetection.objects.filter(job=job).count(), 3)
        self.assertGreaterEqual(sum(AnalyticsRecord.objects.filter(job=job).values_list("count", flat=True)), 2)
        v = Violation.objects.get(job=job)
        self.assertEqual(v.violation_type, "restricted_zone")
        self.assertEqual(v.status, "review")
        self.assertTrue(v.evidence and os.path.getsize(v.evidence.path) > 2000)
        self.assertTrue(Evidence.objects.filter(violation=v).exists())
        self.assertEqual(PlateRecord.objects.count(), 0, "no plate model configured -> no invented plates")
        self.assertIn("anpr", job.summary)
        self.assertFalse(job.summary["anpr"]["enabled"])
        self.assertEqual(self.client.get(reverse("job_detail", args=[job.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("job_status", args=[job.pk])).json()["status"], "completed")

    def test_review_workflow_and_permissions(self):
        self.login(self.operator)
        self.upload()
        v = Violation.objects.get()
        # operator cannot confirm
        self.assertEqual(self.client.post(reverse("update_violation", args=[v.pk, "confirmed"])).status_code, 403)
        v.refresh_from_db()
        self.assertEqual(v.status, "review")
        self.assertEqual(self.client.get(reverse("violation_detail", args=[v.pk])).status_code, 200)
        self.login(self.admin)
        r = self.client.post(reverse("update_violation", args=[v.pk, "confirmed"]), {"note": "clear evidence"})
        self.assertEqual(r.status_code, 302)
        v.refresh_from_db()
        self.assertEqual((v.status, v.reviewed_by, v.review_note), ("confirmed", self.admin, "clear evidence"))
        self.client.post(reverse("review_violation", args=[v.pk]), {"action": "dismissed", "note": "wrong"})
        v.refresh_from_db()
        self.assertEqual(v.status, "dismissed")
        self.client.post(reverse("update_violation", args=[v.pk, "bogus"]))
        v.refresh_from_db()
        self.assertEqual(v.status, "dismissed")
        # open-redirect protection
        r = self.client.post(reverse("update_violation", args=[v.pk, "confirmed"]), {"next": "https://evil.example/x"})
        self.assertEqual(r["Location"], reverse("violations"))

    def test_reports_and_downloads(self):
        self.login(self.operator)
        self.upload()
        job = VideoJob.objects.get()
        for kind in ("summary", "detections", "tracks", "counts", "plates", "violations"):
            r = self.client.get(reverse("report_csv", args=[kind]))
            self.assertEqual(r.status_code, 200, kind)
            self.assertIn("text/csv", r["Content-Type"])
        self.assertEqual(self.client.get(reverse("report_csv", args=["nope"])).status_code, 404)
        pdf = self.client.get(reverse("report_pdf"))
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertTrue(self.client.get(reverse("job_report", args=[job.pk])).content.startswith(b"%PDF"))
        z = self.client.get(reverse("job_evidence_zip", args=[job.pk]))
        self.assertEqual(z.status_code, 200)
        self.assertEqual(z["Content-Type"], "application/zip")
        csv_body = self.client.get(reverse("report_csv", args=["violations"])).content.decode("utf-8-sig")
        self.assertIn("Restricted-zone entry", csv_body)
        # pages with data render
        for name in ("dashboard", "analytics", "vehicles", "tracking", "violations", "evidence"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_analytics_numbers(self):
        self.login(self.operator)
        self.upload()
        from traffic.services import analytics
        t = analytics.totals()
        self.assertEqual(t["unique_vehicles"], 2)
        self.assertEqual((t["crossings_in"], t["crossings_out"]), (1, 1))
        self.assertEqual(t["violations"], 1)
        self.assertEqual(t["plates"], 0)
        ch = analytics.charts()
        self.assertEqual(sum(ch["lanes"]["values"]), 2)
        self.assertEqual(sum(ch["hourly"]["values"]) + sum(ch["daily"]["values"]) > 0, True)

    def test_invalid_extension_and_empty_and_bad_json(self):
        self.login(self.operator)
        r = self.upload(data=b"abc", name="notes.txt")
        self.assertContains(r, "Unsupported file type")
        r = self.upload(data=b"", name="empty.mp4")
        self.assertContains(r, "empty")
        r = self.upload(cfg={"confidence": 7})
        self.assertContains(r, "confidence")
        self.assertEqual(VideoJob.objects.count(), 0)

    def test_corrupt_video_fails_cleanly(self):
        self.login(self.operator)
        self.upload(data=b"this is definitely not a video" * 50, name="broken.mp4")
        job = VideoJob.objects.get()
        self.assertEqual(job.status, "failed")
        self.assertIn("Could not open the video", job.error_message)
        from traffic.models import SystemLog
        self.assertTrue(SystemLog.objects.filter(level="error", source=f"job:{job.pk}").exists())

    def test_missing_model_fails_cleanly(self):
        self.login(self.operator)
        self.upload(cfg={"detector_backend": "yolo-bytetrack"})   # default model path is missing in tests
        job = VideoJob.objects.get()
        self.assertEqual(job.status, "failed")
        self.assertIn("AI model unavailable", job.error_message)

    def test_cancel_before_start_and_rerun_and_reap(self):
        self.login(self.operator)
        self.upload()
        job = VideoJob.objects.get()
        VideoJob.objects.filter(pk=job.pk).update(status="queued", cancel_requested=True)
        process_job(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, "cancelled")
        VideoJob.objects.filter(pk=job.pk).update(status="processing", cancel_requested=False)
        self.assertEqual(reap_stale_jobs(minutes=0), 1)
        job.refresh_from_db()
        self.assertEqual(job.status, "cancelled")
        self.assertIn("interrupted", job.error_message)

    def test_celery_unavailable_is_reported(self):
        from django.test import override_settings
        from traffic.services.jobs import enqueue_job
        job = VideoJob.objects.create(title="q", video="videos/x.mp4")
        with override_settings(USE_CELERY=True):
            with mock.patch("traffic.tasks.process_video_job") as task:
                task.apply_async.side_effect = ConnectionError("redis down")
                self.assertEqual(enqueue_job(job), "failed")
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")
        self.assertIn("Redis", job.error_message)

    def test_delete_job_admin_only(self):
        self.login(self.operator)
        self.upload()
        job = VideoJob.objects.get()
        self.assertEqual(self.client.post(reverse("job_delete", args=[job.pk])).status_code, 403)
        self.login(self.admin)
        self.client.post(reverse("job_delete", args=[job.pk]))
        self.assertFalse(VideoJob.objects.exists())
        self.assertFalse(Violation.objects.exists())
