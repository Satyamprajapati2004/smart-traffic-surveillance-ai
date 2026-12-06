import unittest

import numpy as np

from traffic.pipeline.anpr import (OcrEngine, PlateRecognizer, clean_plate, format_plate, parse_indian_plate)


class PlateParseTests(unittest.TestCase):
    def test_valid_standard_formats(self):
        for raw, exp in [("MH12AB1234", "MH12AB1234"), ("mh 12 ab 1234", "MH12AB1234"), ("DL3CAB1234", "DL3CAB1234"),
                         ("UP14B1234", "UP14B1234"), ("KA01AB1234", "KA01AB1234"), ("TN09BZ0001", "TN09BZ0001")]:
            p = parse_indian_plate(raw)
            self.assertTrue(p.valid, raw)
            self.assertEqual(p.text, exp)
            self.assertEqual(p.fmt, "standard")

    def test_ocr_confusions_corrected(self):
        self.assertEqual(parse_indian_plate("MHI2AB1234").text, "MH12AB1234")
        self.assertEqual(parse_indian_plate("MH12AB123I").text, "MH12AB1231")
        self.assertEqual(parse_indian_plate("MH12AB1234").corrections, 0)
        self.assertEqual(parse_indian_plate("MHI2AB1234").corrections, 1)

    def test_bh_series(self):
        p = parse_indian_plate("22BH1234AA")
        self.assertTrue(p.valid)
        self.assertEqual(p.fmt, "bh-series")

    def test_invalid_rejected_not_guessed(self):
        for raw in ["HELLO", "XX12AB1234", "MH12AB12", "", "12345678", "MH12AB12345678"]:
            self.assertFalse(parse_indian_plate(raw).valid, raw)

    def test_helpers(self):
        self.assertEqual(clean_plate("mh-12 ab/1234"), "MH12AB1234")
        self.assertEqual(format_plate("MH12AB1234"), "MH 12 AB 1234")


class _FakeBox:
    def __init__(self, xyxy, conf):
        class T:
            def __init__(s, v): s.v = v
            def tolist(s): return s.v
            def item(s): return s.v
        self.xyxy, self.conf = [T(xyxy)], [T(conf)]


class _FakeDet:
    """Unit-test double for the plate-detector model (returns one fixed box)."""
    def predict(self, img, conf=0.25, verbose=False):
        class R: boxes = [_FakeBox([10, 20, 90, 50], 0.9)]
        return [R()]


class _FakeOcr(OcrEngine):
    """Unit-test double for the OCR engine."""
    def __init__(self, text, conf): self.text, self.conf, self.calls = text, conf, 0
    def read(self, image):
        self.calls += 1
        return self.text, self.conf


class RecognizerTests(unittest.TestCase):
    frame = np.zeros((200, 300, 3), np.uint8)

    def test_unavailable_without_model(self):
        r = PlateRecognizer("")
        self.assertFalse(r.available)
        self.assertIn("No plate-detector model", r.reason)
        self.assertIsNone(r.read(self.frame, (0, 0, 100, 100)))
        r2 = PlateRecognizer("models/definitely_missing.pt")
        self.assertFalse(r2.available)
        self.assertIn("not found", r2.reason)

    def test_read_with_injected_models(self):
        r = PlateRecognizer("x", plate_detector=_FakeDet(), ocr=_FakeOcr("MHI2AB1234", 0.8))
        reading = r.read(self.frame, (20, 20, 280, 180))
        self.assertIsNotNone(reading)
        self.assertEqual(reading.parse.text, "MH12AB1234")
        self.assertTrue(reading.parse.valid)
        self.assertGreater(reading.crop.size, 0)

    def test_low_confidence_dropped(self):
        r = PlateRecognizer("x", plate_detector=_FakeDet(), ocr=_FakeOcr("MH12AB1234", 0.1), min_ocr_conf=0.3)
        self.assertIsNone(r.read(self.frame, (20, 20, 280, 180)))


if __name__ == "__main__":
    unittest.main()
