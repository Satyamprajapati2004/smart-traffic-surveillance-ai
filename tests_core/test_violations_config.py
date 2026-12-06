import unittest

from traffic.pipeline.config import PipelineConfig, validate_config
from traffic.pipeline.types import Detection, TrackState
from traffic.pipeline.violations import RuleContext, RuleEngine, SignalSource, ViolationEngine

W, H = 1000, 1000


def make_track(tid, pts, vtype="car", t0=0.0, dt=0.1):
    d = Detection((pts[0][0] - 20, pts[0][1] - 40, pts[0][0] + 20, pts[0][1]), .9, vtype, track_id=tid)
    t = TrackState(tid, vtype, d.box, .9, 1, t0, 1, t0, pts[0])
    for i, p in enumerate(pts):
        d = Detection((p[0] - 20, p[1] - 40, p[0] + 20, p[1]), .9, vtype, track_id=tid)
        t.update(d, i + 1, t0 + i * dt, p)
    return t


def ctx(ts=1.0, frame_no=30, signal=None):
    return RuleContext(None, W, H, frame_no, ts, signal or SignalSource({}))


class ConfigTests(unittest.TestCase):
    def test_defaults_valid(self):
        self.assertEqual(validate_config({}), [])

    def test_bad_values_reported(self):
        errs = validate_config({"confidence": 5, "counting_lines": [{"points": [[0, 0]]}], "frame_stride": 0,
                                "violations": {"red_light": {"enabled": True}, "helmet": {"enabled": True},
                                               "overspeed": {"enabled": True}}})
        text = " ".join(errs)
        for needle in ("confidence", "counting_lines[0]", "frame_stride", "stop_line", "helmet", "overspeed"):
            self.assertIn(needle, text)

    def test_unknown_keys_ignored_and_merge(self):
        cfg = PipelineConfig.from_dict({"bogus": 1, "violations": {"overspeed": {"limit_kmh": 30}}})
        self.assertEqual(cfg.violations["overspeed"]["limit_kmh"], 30)
        self.assertIn("gates", cfg.violations["overspeed"])


class RuleAvailabilityTests(unittest.TestCase):
    def test_rules_refuse_without_prerequisites(self):
        eng = RuleEngine(PipelineConfig.from_dict({"violations": {
            "red_light": {"enabled": True, "stop_line": [[0, .5], [1, .5]]},      # no signal source
            "overspeed": {"enabled": True},                                        # no calibration
            "helmet": {"enabled": True},                                           # no model
            "seatbelt": {"enabled": True, "model_path": "models/missing.pt"},      # file missing
            "wrong_way": {"enabled": True}}}).violations)                          # no direction
        st = {s["key"]: s for s in eng.status()}
        for k in ("red_light", "overspeed", "helmet", "seatbelt", "wrong_way"):
            self.assertFalse(st[k]["enabled"], k)
            self.assertTrue(st[k]["reason"], k)
        self.assertEqual(eng.evaluate(ctx(), [make_track(1, [(500, 400), (500, 600)])]), [])


class RuleBehaviourTests(unittest.TestCase):
    def test_red_light_only_on_red(self):
        v = {"red_light": {"enabled": True, "stop_line": [[0, .5], [1, .5]],
                           "signal": {"mode": "timeline", "timeline": [[0, 5, "red"], [5, 10, "green"]]}}}
        t = make_track(1, [(500, 480), (500, 520)])
        eng = RuleEngine(PipelineConfig.from_dict({"violations": v}).violations)
        self.assertEqual(len(eng.evaluate(ctx(ts=2.0, signal=eng.signal), [t])), 1)       # red
        eng2 = RuleEngine(PipelineConfig.from_dict({"violations": v}).violations)
        self.assertEqual(eng2.evaluate(ctx(ts=7.0, signal=eng2.signal), [t]), [])         # green
        eng3 = RuleEngine(PipelineConfig.from_dict({"violations": v}).violations)
        self.assertEqual(eng3.evaluate(ctx(ts=50.0, signal=eng3.signal), [t]), [])        # unknown -> no claim

    def test_red_light_fires_once_per_track(self):
        v = {"red_light": {"enabled": True, "stop_line": [[0, .5], [1, .5]], "signal": {"mode": "manual", "state": "red"}}}
        eng = RuleEngine(PipelineConfig.from_dict({"violations": v}).violations)
        t = make_track(1, [(500, 480), (500, 520)])
        self.assertEqual(len(eng.evaluate(ctx(signal=eng.signal), [t])), 1)
        self.assertEqual(eng.evaluate(ctx(signal=eng.signal), [t]), [])

    def test_manual_signal_api(self):
        s = SignalSource({"mode": "manual"})
        self.assertEqual(s.state_at(0), "unknown")
        s.set_state("RED")
        self.assertEqual(s.state_at(0), "red")
        with self.assertRaises(ValueError):
            s.set_state("purple")

    def test_cycle_signal(self):
        s = SignalSource({"mode": "cycle", "cycle": {"green_s": 10, "yellow_s": 2, "red_s": 8, "offset_s": 0}})
        self.assertEqual([s.state_at(t) for t in (1, 11, 15, 21)], ["green", "yellow", "red", "green"])

    def test_wrong_way(self):
        v = {"wrong_way": {"enabled": True, "allowed_vector": [0, 1], "confirm_frames": 3}}
        eng = RuleEngine(PipelineConfig.from_dict({"violations": v}).violations)
        up = make_track(1, [(500, 900 - i * 30) for i in range(30)])           # moving up, allowed = down
        down = make_track(2, [(300, 100 + i * 30) for i in range(30)])
        out = []
        for n in range(10):
            out += eng.evaluate(ctx(frame_no=n), [up, down])
        self.assertEqual([c.track_id for c in out], [1])

    def test_restricted_zone_with_type_filter(self):
        v = {"restricted_zone": {"enabled": True, "polygon": [[.4, .4], [.6, .4], [.6, .6], [.4, .6]],
                                 "vehicle_types": ["truck"], "min_frames": 3}}
        eng = RuleEngine(PipelineConfig.from_dict({"violations": v}).violations)
        truck, car = make_track(1, [(500, 500)] * 4, "truck"), make_track(2, [(500, 500)] * 4, "car")
        out = []
        for n in range(5):
            out += eng.evaluate(ctx(frame_no=n), [truck, car])
        self.assertEqual([c.track_id for c in out], [1])

    def test_overspeed_gates(self):
        v = {"overspeed": {"enabled": True, "mode": "gates", "limit_kmh": 50,
                           "gates": {"line_a": [[0, .3], [1, .3]], "line_b": [[0, .7], [1, .7]], "distance_m": 20}}}
        # 400 px between gates. fast: 1.0 s -> 20 m/s = 72 km/h ; slow: 2.0 s -> 36 km/h
        def run(dt):
            eng = RuleEngine(PipelineConfig.from_dict({"violations": v}).violations)
            pts = [(500, 250), (500, 350), (500, 650), (500, 750)]
            t = make_track(1, pts, dt=dt / 2.0)   # a->b crossing happens between sample 0-1 and 2-3 => 2 intervals
            out = []
            for i in range(1, len(pts)):
                part = make_track(1, pts[:i + 1], dt=dt / 2.0)
                out += eng.evaluate(ctx(ts=part.last_ts, frame_no=i), [part])
            return out
        self.assertEqual(len(run(1.0)), 1)
        self.assertEqual(run(2.0), [])

    def test_overspeed_homography(self):
        # image 1000x1000 px == 100 m square -> 0.1 m/px. 20 px per 0.1 s = 2 px/0.1s... build 30 m/s track
        v = {"overspeed": {"enabled": True, "mode": "homography", "limit_kmh": 60, "min_track_seconds": 1.0,
                           "homography": {"image_points": [[0, 0], [1, 0], [1, 1], [0, 1]],
                                          "world_points_m": [[0, 0], [100, 0], [100, 100], [0, 100]]}}}
        def run(px_per_step):
            eng = RuleEngine(PipelineConfig.from_dict({"violations": v}).violations)
            pts = [(500, 100 + i * px_per_step) for i in range(25)]
            out = []
            for n in range(6, 26):
                part = make_track(1, pts[:n], dt=0.1)
                out += eng.evaluate(ctx(ts=part.last_ts, frame_no=n - (n % 3)), [part])
            return out
        self.assertGreaterEqual(len(run(30)), 1)   # 30px=3m per 0.1s = 108 km/h
        self.assertEqual(run(10), [])              # 1 m per 0.1 s = 36 km/h

    def test_external_speed_reading(self):
        v = {"overspeed": {"enabled": True, "mode": "external", "limit_kmh": 50,
                           "external": {"trigger_line": [[0, .5], [1, .5]], "max_reading_age_s": 3}}}
        eng = RuleEngine(PipelineConfig.from_dict({"violations": v}).violations)
        t = make_track(1, [(500, 480), (500, 520)])
        self.assertEqual(eng.evaluate(ctx(), [t]), [])               # no reading -> nothing
        self.assertTrue(eng.push_speed_reading(80))
        out = eng.evaluate(ctx(ts=1.0), [t])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].extra["speed_kmh"], 80.0)

    def test_legacy_engine_preserved(self):
        e = ViolationEngine(stop_line_y=100)
        self.assertIsNotNone(e.evaluate_crossing((5, 90), (5, 110), True, 1.0, "7"))
        self.assertIsNone(e.evaluate_crossing((5, 90), (5, 110), False, 1.0))


if __name__ == "__main__":
    unittest.main()
