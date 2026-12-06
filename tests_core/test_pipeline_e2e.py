"""End-to-end pipeline tests on a synthetic video using the diagnostic motion detector (no model weights needed).

These verify the plumbing (capture -> detect -> track -> count -> rules -> evidence -> annotated video) with real
OpenCV I/O. They do NOT measure YOLO accuracy - that needs model weights (see docs/TESTING_GUIDE.md).
"""
import os
import unittest

from tests_core.helpers import make_traffic_video, tmpdir
from traffic.pipeline.config import PipelineConfig
from traffic.pipeline.runner import VideoOpenError, probe_video, run_video
from traffic.pipeline.pipeline import TrafficPipeline
from traffic.pipeline.sinks import MemorySink


def cfg(**kw):
    base = {"detector_backend": "motion", "counting_lines": [{"name": "main", "points": [[0, .5], [1, .5]]}],
            "lanes": [{"name": "left", "polygon": [[0, 0], [.5, 0], [.5, 1], [0, 1]]},
                      {"name": "right", "polygon": [[.5, 0], [1, 0], [1, 1], [.5, 1]]}],
            "detection_interval_s": 0.5, "max_frame_width": 640}
    base.update(kw)
    return PipelineConfig.from_dict(base)


class VideoE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tmpdir()
        cls.video = make_traffic_video(os.path.join(cls.dir, "t.mp4"), frames=150)

    def run_pipe(self, c, out="out.mp4", **kw):
        sink = MemorySink()
        pipe = TrafficPipeline(c, sink=sink, camera_name="TestCam")
        summary = run_video(self.video, pipe, os.path.join(self.dir, out), **kw)
        return pipe, sink, summary

    def test_counting_tracking_and_output_video(self):
        pipe, sink, s = self.run_pipe(cfg())
        snap = pipe.snapshot()
        self.assertEqual(snap["total_in"], 1, snap)      # one vehicle moving down
        self.assertEqual(snap["total_out"], 1, snap)     # one vehicle moving up
        self.assertEqual(len(sink.counts), 2)
        self.assertEqual({c.direction for c in sink.counts}, {"in", "out"})
        self.assertEqual({c.lane for c in sink.counts}, {"left", "right"})
        self.assertEqual(pipe.unique_tracks, 2, "each vehicle must keep ONE id (no double counting)")
        self.assertEqual(len(sink.closed), 2)
        self.assertGreater(len(sink.detections), 4)
        self.assertEqual(s["frames_processed"], 150)
        self.assertGreater(s["avg_fps"], 5)
        out = os.path.join(self.dir, "out.mp4")
        self.assertTrue(os.path.exists(out) and os.path.getsize(out) > 5000)
        info = probe_video(out)
        self.assertGreater(info["frames"], 100)

    def test_frame_stride_and_cancel(self):
        _, _, s = self.run_pipe(cfg(), "s.mp4", frame_stride=3)
        self.assertEqual(s["frames_processed"], 50)
        calls = {"n": 0}
        def stop():
            calls["n"] += 1
            return calls["n"] > 30
        _, _, s2 = self.run_pipe(cfg(), "c.mp4", should_stop=stop)
        self.assertTrue(s2["interrupted"])
        self.assertLess(s2["frames_processed"], 40)

    def test_restricted_zone_violation_with_evidence(self):
        c = cfg(violations={"restricted_zone": {"enabled": True, "polygon": [[.2, .3], [.6, .3], [.6, .8], [.2, .8]],
                                                "min_frames": 4}})
        pipe, sink, _ = self.run_pipe(c, "z.mp4")
        self.assertEqual(len(sink.violations), 1)          # only the vehicle driving through x~180-250
        v = sink.violations[0]
        self.assertEqual(v.code, "restricted_zone")
        self.assertTrue(v.evidence_jpg.startswith(b"\xff\xd8"), "evidence must be a JPEG")
        self.assertGreater(len(v.evidence_jpg), 2000)
        self.assertEqual(v.plate_text, "")                  # ANPR not configured -> no invented plate

    def test_red_light_with_timeline_signal(self):
        v = {"red_light": {"enabled": True, "stop_line": [[0, .5], [1, .5]],
                           "signal": {"mode": "timeline", "timeline": [[0, 100, "red"]]}}}
        _, sink, _ = self.run_pipe(cfg(violations=v), "r.mp4")
        self.assertEqual({x.code for x in sink.violations}, {"red_light"})
        self.assertEqual(len(sink.violations), 2)           # both vehicles cross while 'red'
        v["red_light"]["signal"]["timeline"] = [[0, 100, "green"]]
        _, sink2, _ = self.run_pipe(cfg(violations=v), "g.mp4")
        self.assertEqual(sink2.violations, [])

    def test_disabled_rule_is_reported_not_faked(self):
        c = cfg(violations={"overspeed": {"enabled": True}, "helmet": {"enabled": True}})
        pipe, sink, _ = self.run_pipe(c, "d.mp4")
        self.assertEqual(sink.violations, [])
        msgs = " ".join(m for _, m in sink.logs)
        self.assertIn("Over-speeding", msgs)
        self.assertIn("No helmet", msgs)
        st = {s["key"]: s for s in pipe.status()["rules"]}
        self.assertFalse(st["overspeed"]["enabled"])
        self.assertFalse(pipe.status()["anpr"]["enabled"])

    def test_wrong_way_on_video(self):
        v = {"wrong_way": {"enabled": True, "allowed_vector": [0, 1], "confirm_frames": 3}}
        _, sink, _ = self.run_pipe(cfg(violations=v), "w.mp4")
        self.assertEqual(len(sink.violations), 1)           # the vehicle travelling up
        self.assertEqual(sink.violations[0].code, "wrong_way")

    def test_invalid_and_corrupt_video(self):
        bad = os.path.join(self.dir, "bad.mp4")
        with open(bad, "wb") as f:
            f.write(b"this is not a video" * 100)
        with self.assertRaises(VideoOpenError):
            probe_video(bad)
        with self.assertRaises(VideoOpenError):
            probe_video(os.path.join(self.dir, "missing.mp4"))

    def test_missing_model_gives_clear_error(self):
        from traffic.pipeline.models import ModelUnavailable
        c = PipelineConfig.from_dict({"detector_backend": "yolo-bytetrack", "model_path": "models/nope.pt"})
        with self.assertRaises(ModelUnavailable) as cm:
            TrafficPipeline(c)
        self.assertIn("AI_MODEL_SETUP", str(cm.exception) + "docs/AI_MODEL_SETUP.md") 


if __name__ == "__main__":
    unittest.main()
