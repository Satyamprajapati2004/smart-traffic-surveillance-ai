"""Geometry helpers: lines, polygons, IoU, homography. Coordinates are plain (x, y) tuples."""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

Point = Tuple[float, float]


def side_of_line(p: Point, a: Point, b: Point) -> float:
    """Signed side of point p relative to the directed line a->b (cross product)."""
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _orient(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def segments_intersect(p1: Point, p2: Point, q1: Point, q2: Point) -> bool:
    d1, d2 = _orient(q1, q2, p1), _orient(q1, q2, p2)
    d3, d4 = _orient(p1, p2, q1), _orient(p1, p2, q2)
    return (d1 * d2 < 0) and (d3 * d4 < 0)


def crosses_segment(prev: Point, cur: Point, a: Point, b: Point) -> int:
    """Did the move prev->cur cross the finite segment a-b?  Returns +1 / -1 for the crossing direction, else 0.

    A point lying exactly on the line is treated as being on the non-positive side, so a vehicle that lands
    exactly on the line in one frame is still detected when it leaves it on the next frame (no missed counts).
    +1 = moved from the non-positive to the positive side of the directed line a->b.
    """
    s_prev, s_cur = side_of_line(prev, a, b), side_of_line(cur, a, b)
    if (s_prev > 0) == (s_cur > 0):
        return 0
    denom = s_prev - s_cur
    t = s_prev / denom if denom else 0.0
    x, y = prev[0] + t * (cur[0] - prev[0]), prev[1] + t * (cur[1] - prev[1])
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    if length2 == 0:
        return 0
    u = ((x - a[0]) * dx + (y - a[1]) * dy) / length2
    if not -1e-9 <= u <= 1 + 1e-9:
        return 0
    return 1 if s_cur > 0 else -1


def point_in_polygon(pt: Point, poly: Sequence[Point]) -> bool:
    x, y = pt
    inside = False
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            x_cross = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < x_cross:
                inside = not inside
    return inside


def iou(a: Sequence[float], b: Sequence[float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def box_center(box: Sequence[float]) -> Point:
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def box_bottom_center(box: Sequence[float]) -> Point:
    return ((box[0] + box[2]) / 2.0, float(box[3]))


def box_area(box: Sequence[float]) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def denorm(points: Sequence[Sequence[float]], w: int, h: int) -> List[Point]:
    return [(float(p[0]) * w, float(p[1]) * h) for p in points]


def angle_between_deg(v1: Point, v2: Point) -> float:
    n1, n2 = math.hypot(*v1), math.hypot(*v2)
    if n1 == 0 or n2 == 0:
        return 0.0
    cosv = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(cosv))


class Homography:
    """Image -> ground-plane mapping from 4 point correspondences (needs real surveyed distances)."""

    def __init__(self, image_pts: Sequence[Point], world_pts_m: Sequence[Point]):
        import cv2
        import numpy as np
        if len(image_pts) != 4 or len(world_pts_m) != 4:
            raise ValueError("Homography needs exactly 4 image points and 4 world points")
        self._cv2, self._np = cv2, np
        self.matrix = cv2.getPerspectiveTransform(
            np.array(image_pts, dtype="float32"), np.array(world_pts_m, dtype="float32"))

    def to_world(self, pt: Point) -> Point:
        arr = self._np.array([[[pt[0], pt[1]]]], dtype="float32")
        out = self._cv2.perspectiveTransform(arr, self.matrix)[0][0]
        return float(out[0]), float(out[1])
