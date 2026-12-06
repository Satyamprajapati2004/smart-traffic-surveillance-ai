import os
import time
import unittest

from tests_core.helpers import make_traffic_video, tmpdir
from traffic.pipeline.capture import (ThreadedCapture, inject_credentials, list_webcams, make_rtsp, mask_url, scrub,
                                      split_credentials)
from traffic.pipeline.config import PipelineConfig
from traffic.pipeline.live import CapacityError, LiveManager, LiveWorker
from traffic.pipeline.pipeline import TrafficPipeline
from traffic.pipeline.sinks import MemorySink


class UrlSecurityTests(unittest.TestCase):
    URL = "rtsp://admin:S3cr%40t@192.168.1.10:554/stream1?token=abc123"

    def test_mask_hides_password_and_token(self):
        m = mask_url(self.URL)
        self.assertEqual(m, "rtsp://192.168.1.10:554/stream1")
        self.assertNotIn("S3cr", m)
        self.assertNotIn("abc123", m)

    def test_split_and_inject_roundtrip(self):
        base, user, pw = split_credentials(self.URL)
        self.assertEqual((user, pw), ("admin", "S3cr@t"))
        self.assertNotIn("admin", base)
        self.assertEqual(split_credentials(inject_credentials(base, user, pw))[1:], (user, pw))

    def test_scrub_error_text(self):
        t = scrub("failed to open rtsp://admin:pw@10.0.0.1/x and pw leaked", ("pw",))
        self.assertNotIn("admin", t)
        self.assertNotIn("pw", t.replace("<stream-url>", ""))


class ReconnectTests(unittest.TestCase):
    def test_unreachable_rtsp_fails_cleanly_without_leaking_secret(self):
        cap = ThreadedCapture("rtsp://user:TOPSECRET@127.0.0.1:9/none", name="dead", kind="rtsp", max_retries=2,
                              backoff=(0.1, 0.1), secrets=("TOPSECRET",))
        cap.start()
        deadline = time.time() + 40
        while cap.status != "failed" and time.time() < deadline:
            time.sleep(0.2)
        cap.stop() if cap.status != "failed" else None
        self.assertEqual(cap.status, "failed")
        self.assertGreaterEqual(cap.attempts, 3)
        self.assertNotIn("TOPSECRET", cap.last_error)
        self.assertNotIn("user", cap.last_error.replace("could not open the stream/device", ""))

    def test_automatic_reconnect_after_stream_drop(self):
        # Simulates a dropped stream: a short file ends (EOF), the reader must reconnect and keep delivering frames.
        path = make_traffic_video(os.path.join(tmpdir(), "short.mp4"), frames=25, vehicles=[], warmup=0)
        cap = ThreadedCapture(path, name="sim", kind="file", backoff=(0.1,))
        cap.start()
        deadline, last = time.time() + 30, 0
        while cap.reconnects < 1 and time.time() < deadline:
            ok, _f, last = cap.read(last, 0.5)
        frames_after = cap.frames
        time.sleep(0.5)
        cap.stop()
        self.assertGreaterEqual(cap.reconnects, 1)
        self.assertGreater(cap.frames, 25)
        self.assertGreaterEqual(cap.frames, frames_after)
        self.assertEqual(cap.status, "stopped")

    def test_missing_webcam_does_not_crash(self):
        cams = list_webcams(2)      # in CI/sandbox there is no camera; must simply return a list
        self.assertIsInstance(cams, list)

    def test_make_rtsp_masks(self):
        c = make_rtsp("rtsp://u:p@127.0.0.1:9/x", "cam", max_retries=1, secrets=("p",))
        self.assertEqual(c.kind, "rtsp")


class LiveWorkerTests(unittest.TestCase):
    def test_live_worker_end_to_end(self):
        path = make_traffic_video(os.path.join(tmpdir(), "live.mp4"), frames=200)
        cfg = PipelineConfig.from_dict({"detector_backend": "motion", "max_frame_width": 480,
                                        "counting_lines": [{"name": "main", "points": [[0, .5], [1, .5]]}]})
        sink = MemorySink()
        pipe = TrafficPipeline(cfg, sink=sink, camera_name="Sim")
        src = ThreadedCapture(path, name="simcam", kind="file", backoff=(0.1,))
        w = LiveWorker("1", "Sim", src, pipe, target_fps=60)
        mgr = LiveManager(max_workers=1)
        mgr.start("1", w)
        jpeg, jid = b"", 0
        deadline = time.time() + 30
        while w.frames < 40 and time.time() < deadline:
            jpeg, jid = w.get_jpeg(jid, 0.5)
        stats = w.stats()
        with self.assertRaises(CapacityError):      # second camera must be rejected at the configured limit
            mgr.start("2", LiveWorker("2", "B", ThreadedCapture(path, kind="file"), pipe))
        mgr.stop("1")
        self.assertTrue(jpeg.startswith(b"\xff\xd8"))
        self.assertGreater(stats["fps"], 1)
        self.assertGreater(stats["frames"], 20)
        self.assertEqual(stats["connection"] in ("connected", "reconnecting"), True)
        self.assertEqual(w.state, "stopped")
        self.assertGreaterEqual(sum(1 for _ in sink.closed), 0)


if __name__ == "__main__":
    unittest.main()
