"""Lightweight IoU tracker used when Ultralytics' built-in ByteTrack is not in use."""
from __future__ import annotations

from typing import Dict, List

from .geometry import box_center, iou
from .types import Detection


class IoUTracker:
    """Greedy IoU association with constant-velocity prediction.

    New tracks only receive a public ID after `min_hits` matches, which suppresses one-frame
    noise. This is deliberately simple; ByteTrack (via Ultralytics) is the default tracker for
    YOLO-based deployments.
    """

    def __init__(self, iou_thresh: float = 0.25, max_age: int = 30, min_hits: int = 2):
        self.iou_thresh, self.max_age, self.min_hits = iou_thresh, max_age, min_hits
        self.tracks: Dict[int, dict] = {}
        self._next_public = 1
        self._next_internal = 1
        self._frame = 0

    def reset(self) -> None:
        self.tracks.clear()
        self._next_public = self._next_internal = 1
        self._frame = 0

    @staticmethod
    def _predict(t: dict):
        k = t["missing"] + 1
        dx, dy = t["vel"][0] * k, t["vel"][1] * k
        b = t["box"]
        return (b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy)

    def update(self, dets: List[Detection]) -> List[Detection]:
        self._frame += 1
        pairs = []
        for di, d in enumerate(dets):
            for key, t in self.tracks.items():
                score = iou(d.box, self._predict(t))
                if d.vehicle_type != t["type"]:
                    score *= 0.7
                if score >= self.iou_thresh:
                    pairs.append((score, di, key))
        pairs.sort(reverse=True)
        used_d, used_t = set(), set()
        for _score, di, key in pairs:
            if di in used_d or key in used_t:
                continue
            used_d.add(di)
            used_t.add(key)
            t, d = self.tracks[key], dets[di]
            oc, nc = box_center(t["box"]), box_center(d.box)
            k = t["missing"] + 1
            nv = ((nc[0] - oc[0]) / k, (nc[1] - oc[1]) / k)
            t["vel"] = (0.5 * t["vel"][0] + 0.5 * nv[0], 0.5 * t["vel"][1] + 0.5 * nv[1])
            t["box"], t["missing"], t["type"] = d.box, 0, d.vehicle_type
            t["hits"] += 1
            if t["hits"] >= self.min_hits:
                if t["public_id"] is None:
                    t["public_id"] = self._next_public
                    self._next_public += 1
                d.track_id = t["public_id"]
        for key in list(self.tracks):  # age unmatched tracks that existed before this frame
            t = self.tracks[key]
            if key not in used_t and t["born"] != self._frame:
                t["missing"] += 1
                if t["missing"] > self.max_age:
                    del self.tracks[key]
        for di, d in enumerate(dets):
            if di not in used_d:
                key = self._next_internal
                self._next_internal += 1
                self.tracks[key] = {"box": d.box, "vel": (0.0, 0.0), "missing": 0, "hits": 1,
                                    "type": d.vehicle_type, "public_id": None, "born": self._frame}
        return [d for d in dets if d.track_id is not None]
