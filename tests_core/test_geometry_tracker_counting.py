import unittest

from traffic.pipeline.counting import LineCounter
from traffic.pipeline.geometry import (Homography, angle_between_deg, iou, point_in_polygon, segments_intersect,
                                       side_of_line)
from traffic.pipeline.tracker import IoUTracker
from traffic.pipeline.types import Detection, normalize_vehicle_type


class GeometryTests(unittest.TestCase):
    def test_segment_intersection(self):
        self.assertTrue(segments_intersect((0, 0), (10, 10), (0, 10), (10, 0)))
        self.assertFalse(segments_intersect((0, 0), (1, 1), (5, 5), (6, 7)))

    def test_point_in_polygon(self):
        poly = [(0, 0), (10, 0), (10, 10), (0, 10)]
        self.assertTrue(point_in_polygon((5, 5), poly))
        self.assertFalse(point_in_polygon((15, 5), poly))
        self.assertFalse(point_in_polygon((1, 1), [(0, 0), (1, 1)]))

    def test_iou(self):
        self.assertAlmostEqual(iou((0, 0, 10, 10), (0, 0, 10, 10)), 1.0)
        self.assertEqual(iou((0, 0, 10, 10), (20, 20, 30, 30)), 0.0)
        self.assertAlmostEqual(iou((0, 0, 10, 10), (5, 0, 15, 10)), 1 / 3, places=5)

    def test_side_and_angle(self):
        self.assertGreater(side_of_line((5, 8), (0, 5), (10, 5)), 0)  # below a left->right line
        self.assertAlmostEqual(angle_between_deg((1, 0), (0, 1)), 90.0)
        self.assertAlmostEqual(angle_between_deg((1, 0), (-1, 0)), 180.0)

    def test_homography_metric_distance(self):
        # image square 100px -> 10 m ground square
        h = Homography([(0, 0), (100, 0), (100, 100), (0, 100)], [(0, 0), (10, 0), (10, 10), (0, 10)])
        a, b = h.to_world((0, 0)), h.to_world((100, 100))
        self.assertAlmostEqual(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5, 14.142, places=2)
        with self.assertRaises(ValueError):
            Homography([(0, 0)], [(0, 0)])

    def test_vehicle_type_mapping(self):
        self.assertEqual(normalize_vehicle_type("Motorbike"), "motorcycle")
        self.assertEqual(normalize_vehicle_type("auto-rickshaw"), "auto")
        self.assertIsNone(normalize_vehicle_type("person"))


class TrackerTests(unittest.TestCase):
    def test_ids_stable_and_unique(self):
        t = IoUTracker()
        seen = {0: set(), 1: set()}
        for i in range(12):
            out = t.update([Detection((10 + i * 6, 10, 70 + i * 6, 50), .9, "car"),
                            Detection((300, 100 + i * 4, 360, 150 + i * 4), .8, "bus")])
            for d in out:
                seen[0 if d.vehicle_type == "car" else 1].add(d.track_id)
        self.assertEqual(len(seen[0]), 1)
        self.assertEqual(len(seen[1]), 1)
        self.assertNotEqual(seen[0], seen[1])

    def test_one_frame_noise_gets_no_id(self):
        t = IoUTracker()
        self.assertEqual(t.update([Detection((0, 0, 10, 10), .9, "car")]), [])
        self.assertEqual(t.update([]), [])

    def test_track_survives_short_occlusion(self):
        t = IoUTracker(max_age=10)
        ids = []
        for i in range(4):
            ids += [d.track_id for d in t.update([Detection((10 + i * 5, 10, 60 + i * 5, 50), .9, "car")])]
        for _ in range(3):
            t.update([])
        ids += [d.track_id for d in t.update([Detection((10 + 7 * 5, 10, 60 + 7 * 5, 50), .9, "car")])]
        self.assertEqual(len(set(ids)), 1)


class CounterTests(unittest.TestCase):
    def setUp(self):
        self.c = LineCounter([{"name": "L", "points": [[0, .5], [1, .5]]}],
                             [{"name": "left", "polygon": [[0, 0], [.5, 0], [.5, 1], [0, 1]]},
                              {"name": "right", "polygon": [[.5, 0], [1, 0], [1, 1], [.5, 1]]}])
        self.size = (100, 100)

    def test_direction_and_no_double_count(self):
        ev = self.c.update(1, "car", (20, 40), (20, 60), self.size, 1, 0.1, "left")
        self.assertEqual([(e.direction, e.lane) for e in ev], [("in", "left")])
        # jitter back and forth over the same line must not count again
        self.assertEqual(self.c.update(1, "car", (20, 60), (20, 40), self.size, 2, 0.2, "left"), [])
        self.assertEqual(self.c.update(1, "car", (20, 40), (20, 60), self.size, 3, 0.3, "left"), [])
        ev = self.c.update(2, "bus", (70, 60), (70, 40), self.size, 4, 0.4, "right")
        self.assertEqual([(e.direction, e.lane) for e in ev], [("out", "right")])
        s = self.c.snapshot()
        self.assertEqual((s["total_in"], s["total_out"]), (1, 1))
        self.assertEqual(s["lanes"]["left"]["by_type"]["car"], 1)
        self.assertEqual(s["lines"]["L"]["out_by_type"]["bus"], 1)

    def test_invert_and_miss(self):
        c = LineCounter([{"name": "L", "points": [[0, .5], [1, .5]], "invert": True}])
        self.assertEqual(c.update(1, "car", (20, 40), (20, 60), self.size, 1, 0)[0].direction, "out")
        self.assertEqual(c.update(2, "car", (20, 10), (20, 20), self.size, 1, 0), [])
        self.assertEqual(c.update(3, "car", None, (20, 20), self.size, 1, 0), [])

    def test_lane_of(self):
        self.assertEqual(self.c.lane_of((10, 10), self.size), "left")
        self.assertEqual(self.c.lane_of((90, 10), self.size), "right")


if __name__ == "__main__":
    unittest.main()
