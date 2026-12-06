"""ANPR review workflow + DjangoSink persistence. Plate rows are created through the same sink the pipeline uses
(from hand-made PlateEvent inputs); no OCR model is involved here - see tests_core for parsing/recognizer tests."""
import numpy as np
from django.urls import reverse
from django.utils import timezone

from traffic.models import Evidence, PlateRecord, TrackingSession, VehicleTrack, Violation
from traffic.pipeline.annotate import encode_jpg
from traffic.pipeline.types import PlateEvent, TrackState, Detection, ViolationEvent
from traffic.services.persistence import DjangoSink
from .base import BaseCase


def crop():
    return encode_jpg(np.full((40, 120, 3), 200, np.uint8))


class SinkAndAnprTests(BaseCase):
    def setUp(self):
        self.session = TrackingSession.objects.create(mode="video")
        self.sink = DjangoSink(self.session.pk, None, None, time_base=timezone.now())

    def track(self, tid=7):
        d = Detection((10, 10, 90, 60), .9, "car", track_id=tid)
        t = TrackState(tid, "car", d.box, .9, 1, 0.0, 1, 2.0, (50, 60))
        t.update(d, 1, 0.0, (50, 60))
        return t

    def test_tracks_plates_and_violations_persist(self):
        t = self.track()
        self.sink.on_track_open(t)
        self.sink.on_plate(PlateEvent(7, "MH12AB1234", "MHI2AB1234", 0.81, True, "standard", crop(), 5, 1.0))
        self.sink.on_plate(PlateEvent(7, "MH12AB1234", "MH12AB1234", 0.90, True, "standard", crop(), 9, 1.5))  # duplicate -> no 2nd row
        self.sink.on_violation(ViolationEvent("red_light", "crossed on red", 7, "car", 0.8, "MH12AB1234", crop(), 6, 1.2))
        self.sink.on_track_close(t)
        self.sink.flush()
        self.assertEqual(VehicleTrack.objects.filter(session=self.session).count(), 1)
        self.assertEqual(PlateRecord.objects.count(), 1)
        self.assertAlmostEqual(PlateRecord.objects.get().confidence, 0.90, places=2)
        v = Violation.objects.get()
        self.assertEqual((v.violation_type, v.plate_text, v.status), ("red_light", "MH12AB1234", "review"))
        self.assertEqual(Evidence.objects.count(), 2)  # plate crop + violation image
        self.assertEqual(VehicleTrack.objects.get().vehicle_type, "car")

    def test_review_actions(self):
        self.sink.on_plate(PlateEvent(3, "MH12AB12", "MH12AB12", 0.5, False, "unrecognized", crop(), 1, 0.1))
        self.sink.flush()
        p = PlateRecord.objects.get()
        self.login(self.operator)
        r = self.client.post(reverse("plate_review", args=[p.pk, "correct"]), {"corrected_text": "mh 12 ab 1234"})
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertEqual((p.corrected_text, p.status, p.final_text, p.reviewed_by), ("MH12AB1234", "corrected", "MH12AB1234", self.operator))
        bad = self.client.post(reverse("plate_review", args=[p.pk, "correct"]), {"corrected_text": "x"}, follow=True)
        self.assertContains(bad, "Enter the full registration number")
        self.client.post(reverse("plate_review", args=[p.pk, "reject"]))
        p.refresh_from_db()
        self.assertEqual(p.status, "rejected")
        self.assertEqual(self.client.post(reverse("plate_review", args=[p.pk, "explode"])).status_code, 302)

    def test_search_and_history(self):
        self.sink.on_plate(PlateEvent(1, "KA01AB1234", "KA01AB1234", 0.9, True, "standard", crop(), 1, 0.1))
        self.sink.on_plate(PlateEvent(2, "MH12AB1234", "MH12AB1234", 0.9, True, "standard", crop(), 2, 0.2))
        self.sink.flush()
        self.login(self.operator)
        body = self.client.get(reverse("anpr"), {"q": "ka01"}).content.decode()
        self.assertIn("KA01AB1234", body)
        self.assertNotIn("MH12AB1234", body)
        self.assertEqual(self.client.get(reverse("plate_history", args=["MH12AB1234"])).status_code, 200)

    def test_flush_failure_keeps_buffer(self):
        from unittest import mock
        from django.db import DatabaseError
        self.sink.on_plate(PlateEvent(1, "KA01AB1234", "KA01AB1234", 0.9, True, "standard", crop(), 1, 0.1))
        with mock.patch.object(DjangoSink, "_write", side_effect=DatabaseError("db down")):
            self.sink.flush()
        self.assertEqual(self.sink.write_errors, 1)
        self.assertEqual(len(self.sink.plates), 1)
        self.sink.flush()   # recovery
        self.assertEqual(PlateRecord.objects.count(), 1)
