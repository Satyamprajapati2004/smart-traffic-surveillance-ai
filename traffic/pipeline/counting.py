"""Configurable virtual counting lines with per-track de-duplication and lane assignment."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .geometry import crosses_segment, denorm, point_in_polygon
from .types import CountEvent, VEHICLE_TYPES


class LineCounter:
    """Counts a tracked vehicle at most once per line.

    Direction: for a line drawn p1->p2, 'in' means the vehicle ends on the positive side of the
    cross product (for a left->right line that is moving DOWN the image, towards the camera).
    Set "invert": true on a line to swap in/out.
    """

    def __init__(self, lines: Sequence[Dict[str, Any]], lanes: Sequence[Dict[str, Any]] = ()):
        self.lines = []
        for i, ln in enumerate(lines):
            self.lines.append({"name": ln.get("name") or f"line{i + 1}", "points": ln["points"],
                               "invert": bool(ln.get("invert", False))})
        self.lanes = [{"name": l.get("name") or f"lane{i + 1}", "polygon": l["polygon"]} for i, l in enumerate(lanes)]
        self._counted: Set[Tuple[int, str]] = set()
        self.totals: Dict[str, Dict[str, Dict[str, int]]] = {
            ln["name"]: {"in": {t: 0 for t in VEHICLE_TYPES}, "out": {t: 0 for t in VEHICLE_TYPES}}
            for ln in self.lines}
        self.lane_totals: Dict[str, Dict[str, int]] = {l["name"]: {t: 0 for t in VEHICLE_TYPES} for l in self.lanes}

    def lane_of(self, point: Tuple[float, float], size: Tuple[int, int]) -> str:
        w, h = size
        for lane in self.lanes:
            if point_in_polygon(point, denorm(lane["polygon"], w, h)):
                return lane["name"]
        return ""

    def update(self, track_id: int, vehicle_type: str, prev: Optional[Tuple[float, float]],
               cur: Tuple[float, float], size: Tuple[int, int], frame_no: int, ts: float,
               lane: str = "") -> List[CountEvent]:
        events: List[CountEvent] = []
        if prev is None:
            return events
        w, h = size
        for ln in self.lines:
            key = (track_id, ln["name"])
            if key in self._counted:
                continue
            a, b = denorm(ln["points"], w, h)
            crossing = crosses_segment(prev, cur, a, b)
            if not crossing:
                continue
            direction = "in" if crossing > 0 else "out"
            if ln["invert"]:
                direction = "out" if direction == "in" else "in"
            self._counted.add(key)
            self.totals[ln["name"]][direction][vehicle_type] = self.totals[ln["name"]][direction].get(vehicle_type, 0) + 1
            if lane:
                self.lane_totals.setdefault(lane, {t: 0 for t in VEHICLE_TYPES})
                self.lane_totals[lane][vehicle_type] = self.lane_totals[lane].get(vehicle_type, 0) + 1
            events.append(CountEvent(track_id, vehicle_type, ln["name"], direction, lane, frame_no, ts))
        return events

    def snapshot(self) -> Dict[str, Any]:
        lines = {}
        tin = tout = 0
        for name, d in self.totals.items():
            i, o = sum(d["in"].values()), sum(d["out"].values())
            lines[name] = {"in": i, "out": o, "in_by_type": dict(d["in"]), "out_by_type": dict(d["out"])}
            tin += i
            tout += o
        return {"lines": lines, "total_in": tin, "total_out": tout,
                "lanes": {k: {"total": sum(v.values()), "by_type": dict(v)} for k, v in self.lane_totals.items()}}
