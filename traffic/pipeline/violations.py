"""Rule-based traffic-violation evaluation.

Design principles (important for a safety/enforcement-adjacent system):
* A rule only runs when everything it needs is configured: signal-state source (red light),
  surveyed calibration (speed), legal direction (wrong way), specialist model weights (helmet,
  seat belt). Otherwise it is reported as *disabled with a reason* - never guessed.
* Every candidate is only a candidate: it is stored with evidence for human review.
"""
from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .geometry import Homography, angle_between_deg, crosses_segment, denorm, point_in_polygon
from .models import ModelUnavailable, load_yolo, resolve_model_path
from .types import TrackState

# ----------------------------------------------------------------------------- legacy API
@dataclass
class ViolationCandidate:
    code: str
    description: str
    timestamp_seconds: float
    track_id: Any = ""
    confidence: float = 0.0
    vehicle_type: str = ""
    frame_no: int = 0
    extra: Dict[str, Any] = field(default_factory=dict)


class ViolationEngine:
    """Original single-rule helper kept for backwards compatibility (stop line in pixels)."""

    def __init__(self, stop_line_y=None, restricted_polygon=None):
        self.stop_line_y = stop_line_y
        self.restricted_polygon = restricted_polygon

    def evaluate_crossing(self, previous_center, current_center, signal_is_red, timestamp, track_id=""):
        """Return a red-light candidate only when a configured stop line is crossed on red."""
        if self.stop_line_y is None or not signal_is_red or not previous_center or not current_center:
            return None
        if previous_center[1] < self.stop_line_y <= current_center[1]:
            return ViolationCandidate("red_light", "Vehicle crossed configured stop line while signal state was red.",
                                      timestamp, track_id)
        return None


# ----------------------------------------------------------------------------- signal state
class SignalSource:
    """Signal state provider. Modes: manual/external (set via set_state / API), timeline, cycle."""

    def __init__(self, cfg: Dict[str, Any] | None = None):
        cfg = cfg or {}
        self.mode = cfg.get("mode", "disabled")
        self.state = (cfg.get("state") or "unknown").lower()
        self.timeline = cfg.get("timeline") or []   # [[start_s, end_s, "red"], ...] in video seconds
        self.cycle = cfg.get("cycle") or {}

    def set_state(self, state: str) -> None:
        if state.lower() not in ("red", "yellow", "green", "unknown"):
            raise ValueError("state must be red, yellow, green or unknown")
        self.state = state.lower()

    def state_at(self, ts: float) -> str:
        if self.mode in ("manual", "external"):
            return self.state
        if self.mode == "timeline":
            for seg in self.timeline:
                if len(seg) == 3 and seg[0] <= ts < seg[1]:
                    return str(seg[2]).lower()
            return "unknown"
        if self.mode == "cycle":
            g, y, r = (float(self.cycle.get(k, 0)) for k in ("green_s", "yellow_s", "red_s"))
            total = g + y + r
            if total <= 0:
                return "unknown"
            t = (ts + float(self.cycle.get("offset_s", 0))) % total
            return "green" if t < g else "yellow" if t < g + y else "red"
        return "unknown"


@dataclass
class RuleContext:
    frame: Any
    w: int
    h: int
    frame_no: int
    ts: float
    signal: SignalSource


# ----------------------------------------------------------------------------- rules
class Rule:
    code = ""
    label = ""
    requires = ""

    def __init__(self, cfg: Dict[str, Any]):
        self.cfg = cfg
        self.enabled = bool(cfg.get("enabled"))
        self.reason = "" if self.enabled else "Disabled in camera configuration."
        if self.enabled:
            problem = self._check()
            if problem:
                self.enabled, self.reason = False, problem
        self._fired: Set[int] = set()

    def _check(self) -> str:
        return ""

    def evaluate(self, ctx: RuleContext, tracks: Sequence[TrackState]) -> List[ViolationCandidate]:
        return []

    def _cand(self, ctx: RuleContext, t: TrackState, text: str, conf: Optional[float] = None, **extra):
        self._fired.add(t.track_id)
        return ViolationCandidate(self.code, text, ctx.ts, t.track_id, float(conf if conf is not None else t.conf),
                                  t.vehicle_type, ctx.frame_no, extra)


class RedLightRule(Rule):
    code, label = "red_light", "Red-light jumping"
    requires = "stop line + signal-state source (manual/external API, timeline or cycle)"

    def _check(self):
        if len(self.cfg.get("stop_line", [])) != 2:
            return "stop_line not configured."
        if (self.cfg.get("signal") or {}).get("mode") not in ("manual", "external", "timeline", "cycle"):
            return "No signal-state source configured; red-light events are never inferred from video alone."
        return ""

    def _crossed(self, t, a, b) -> bool:
        c = crosses_segment(t.prev_point, t.point, a, b)
        want = self.cfg.get("direction", "any")
        return bool(c) and (want == "any" or (want == "in") == (c > 0))

    def evaluate(self, ctx, tracks):
        state = ctx.signal.state_at(ctx.ts)
        if state != "red":
            return []
        a, b = denorm(self.cfg["stop_line"], ctx.w, ctx.h)
        out = []
        for t in tracks:
            if t.track_id in self._fired or t.prev_point is None:
                continue
            if self._crossed(t, a, b):
                out.append(self._cand(ctx, t, "Vehicle crossed the configured stop line while the signal state was red."))
        return out


class WrongWayRule(Rule):
    code, label = "wrong_way", "Wrong-way driving"
    requires = "allowed direction vector of travel"

    def __init__(self, cfg):
        super().__init__(cfg)
        self._hits: Dict[int, int] = defaultdict(int)

    def _check(self):
        v = self.cfg.get("allowed_vector") or []
        return "" if len(v) == 2 and any(v) else "allowed_vector not configured."

    def evaluate(self, ctx, tracks):
        allowed = tuple(self.cfg["allowed_vector"])
        confirm = int(self.cfg.get("confirm_frames", 5))
        diag = (ctx.w ** 2 + ctx.h ** 2) ** 0.5
        min_disp = float(self.cfg.get("min_displacement_frac", 0.06)) * diag
        types = set(self.cfg.get("vehicle_types") or [])
        out = []
        for t in tracks:
            if t.track_id in self._fired or (types and t.vehicle_type not in types):
                continue
            n = min(len(t.history), 30)
            if n < 8:
                continue
            p0, p1 = t.history[-n][2], t.history[-1][2]
            vec = (p1[0] - p0[0], p1[1] - p0[1])
            if (vec[0] ** 2 + vec[1] ** 2) ** 0.5 < min_disp:
                self._hits[t.track_id] = 0
                continue
            if angle_between_deg(vec, allowed) > float(self.cfg.get("angle_threshold_deg", 120)):
                self._hits[t.track_id] += 1
                if self._hits[t.track_id] >= confirm:
                    out.append(self._cand(ctx, t, "Sustained movement against the configured direction of travel."))
            else:
                self._hits[t.track_id] = 0
        return out


class RestrictedZoneRule(Rule):
    code, label = "restricted_zone", "Restricted-zone entry"
    requires = "restricted-zone polygon"

    def _check(self):
        return "" if len(self.cfg.get("polygon", [])) >= 3 else "polygon not configured."

    def evaluate(self, ctx, tracks):
        poly = denorm(self.cfg["polygon"], ctx.w, ctx.h)
        types = set(self.cfg.get("vehicle_types") or [])
        need = int(self.cfg.get("min_frames", 8))
        out = []
        for t in tracks:
            if t.track_id in self._fired or (types and t.vehicle_type not in types):
                continue
            if point_in_polygon(t.point, poly):
                t.zone_frames["rz"] = t.zone_frames.get("rz", 0) + 1
                if t.zone_frames["rz"] >= need:
                    out.append(self._cand(ctx, t, "Vehicle remained inside the configured restricted zone."))
            else:
                t.zone_frames["rz"] = 0
        return out


class OverspeedRule(Rule):
    code, label = "overspeed", "Over-speeding"
    requires = "surveyed calibration (homography or two gates with measured distance) or external speed input"

    def __init__(self, cfg):
        super().__init__(cfg)
        self._h: Optional[Homography] = None
        self._h_size: Tuple[int, int] = (0, 0)
        self._gate_times: Dict[int, Dict[str, float]] = defaultdict(dict)
        self._over_hits: Dict[int, int] = defaultdict(int)
        self._readings: deque = deque(maxlen=20)
        self._now = 0.0
        self.last_speed: Dict[int, float] = {}

    def _check(self):
        mode = self.cfg.get("mode")
        if mode == "homography":
            h = self.cfg.get("homography", {})
            if len(h.get("image_points", [])) != 4 or len(h.get("world_points_m", [])) != 4:
                return "Homography calibration incomplete (4 image points + 4 surveyed ground points)."
        elif mode == "gates":
            g = self.cfg.get("gates", {})
            if len(g.get("line_a", [])) != 2 or len(g.get("line_b", [])) != 2 or float(g.get("distance_m", 0)) <= 0:
                return "Speed gates incomplete (two lines + measured distance in metres)."
        elif mode == "external":
            if len(self.cfg.get("external", {}).get("trigger_line", [])) != 2:
                return "External speed mode needs a trigger line."
        else:
            return "No speed calibration configured; speed is never estimated without it."
        return ""

    def push_reading(self, speed_kmh: float) -> None:
        """External (radar/loop) speed reading; assigned to the next vehicle crossing the trigger line."""
        self._readings.append((self._now, float(speed_kmh)))

    def _limit(self) -> float:
        return float(self.cfg.get("limit_kmh", 50)) + float(self.cfg.get("tolerance_kmh", 0))

    def evaluate(self, ctx, tracks):
        self._now = ctx.ts
        mode = self.cfg["mode"]
        out = []
        for t in tracks:
            if t.track_id in self._fired:
                continue
            speed = None
            if mode == "homography":
                speed = self._homography_speed(ctx, t)
            elif mode == "gates":
                speed = self._gate_speed(ctx, t)
            elif mode == "external":
                speed = self._external_speed(ctx, t)
            if speed is None:
                continue
            self.last_speed[t.track_id] = speed
            if speed > self._limit():
                self._over_hits[t.track_id] += 1
                if mode != "homography" or self._over_hits[t.track_id] >= 2:
                    out.append(self._cand(ctx, t, f"Estimated speed {speed:.0f} km/h exceeds limit "
                                                   f"{self.cfg.get('limit_kmh', 50)} km/h ({mode} calibration).",
                                          speed_kmh=round(speed, 1), mode=mode))
        return out

    def _homography_speed(self, ctx, t) -> Optional[float]:
        if self._h is None or self._h_size != (ctx.w, ctx.h):
            hc = self.cfg["homography"]
            self._h = Homography(denorm(hc["image_points"], ctx.w, ctx.h), [tuple(p) for p in hc["world_points_m"]])
            self._h_size = (ctx.w, ctx.h)
        if len(t.history) < 6 or ctx.frame_no % 3:
            return None
        hist = list(t.history)
        span = hist[-1][1] - hist[0][1]
        if span < float(self.cfg.get("min_track_seconds", 1.0)):
            return None
        pts = [(h[1], self._h.to_world(h[2])) for h in hist]
        speeds, anchor = [], pts[0]
        for ts, wp in pts[1:]:
            dt = ts - anchor[0]
            if dt >= 0.5:
                d = ((wp[0] - anchor[1][0]) ** 2 + (wp[1] - anchor[1][1]) ** 2) ** 0.5
                speeds.append(d / dt * 3.6)
                anchor = (ts, wp)
        if len(speeds) < 2:
            return None
        speeds.sort()
        return speeds[len(speeds) // 2]

    def _gate_speed(self, ctx, t) -> Optional[float]:
        if t.prev_point is None:
            return None
        g = self.cfg["gates"]
        times = self._gate_times[t.track_id]
        for key in ("line_a", "line_b"):
            if key not in times:
                a, b = denorm(g[key], ctx.w, ctx.h)
                if crosses_segment(t.prev_point, t.point, a, b):
                    times[key] = ctx.ts
        if len(times) == 2:
            dt = abs(times["line_b"] - times["line_a"])
            if dt >= 0.2:
                return float(g["distance_m"]) / dt * 3.6
        return None

    def _external_speed(self, ctx, t) -> Optional[float]:
        if t.prev_point is None or not self._readings:
            return None
        a, b = denorm(self.cfg["external"]["trigger_line"], ctx.w, ctx.h)
        if not crosses_segment(t.prev_point, t.point, a, b):
            return None
        max_age = float(self.cfg["external"].get("max_reading_age_s", 3.0))
        while self._readings:
            ts, spd = self._readings.popleft()
            if ctx.ts - ts <= max_age:
                return spd
        return None


def _norm_name(s: str) -> str:
    return re.sub(r"[\s\-]+", "_", str(s).lower().strip())


class SpecialistRule(Rule):
    """Helmet / seat-belt rule: needs a dedicated trained model that outputs a violation class."""
    target_type = "motorcycle"
    max_calls_per_frame = 3

    def __init__(self, cfg):
        super().__init__(cfg)
        self._model = None
        self._hits: Dict[int, int] = defaultdict(int)
        self._best: Dict[int, float] = defaultdict(float)
        self._classes = {_norm_name(c) for c in cfg.get("violation_classes", [])}

    def _check(self):
        p = self.cfg.get("model_path", "")
        if not p:
            return f"No {self.code} model configured: a generic COCO model cannot detect this."
        if not resolve_model_path(p):
            return f"Model file '{p}' not found."
        return ""

    def _roi(self, t: TrackState, w: int, h: int):
        raise NotImplementedError

    def evaluate(self, ctx, tracks):
        if self._model is None:
            try:
                self._model = load_yolo(self.cfg["model_path"], f"{self.code} model")
            except ModelUnavailable as exc:
                self.enabled, self.reason = False, str(exc)
                return []
        out, calls = [], 0
        interval = int(self.cfg.get("interval_frames", 6))
        for t in tracks:
            if t.track_id in self._fired or t.vehicle_type != self.target_type:
                continue
            if (ctx.frame_no + t.track_id) % interval or calls >= self.max_calls_per_frame:
                continue
            x1, y1, x2, y2 = self._roi(t, ctx.w, ctx.h)
            if x2 - x1 < 16 or y2 - y1 < 16:
                continue
            calls += 1
            res = self._model.predict(ctx.frame[y1:y2, x1:x2], conf=float(self.cfg.get("conf", 0.45)), verbose=False)[0]
            names = res.names
            found = 0.0
            for b in getattr(res, "boxes", None) or []:
                if _norm_name(names[int(b.cls[0].item())]) in self._classes:
                    found = max(found, float(b.conf[0].item()))
            if found:
                self._hits[t.track_id] += 1
                self._best[t.track_id] = max(self._best[t.track_id], found)
                if self._hits[t.track_id] >= int(self.cfg.get("confirm_hits", 3)):
                    out.append(self._cand(ctx, t, f"Specialist model reported '{self.label}' on {self._hits[t.track_id]} "
                                                  f"checks.", self._best[t.track_id]))
            else:
                self._hits[t.track_id] = 0
        return out


class HelmetRule(SpecialistRule):
    code, label, target_type = "no_helmet", "No helmet", "motorcycle"
    requires = "trained helmet model with a 'no helmet' class (models/helmet_model.pt)"

    def _roi(self, t, w, h):
        x1, y1, x2, y2 = t.box
        bh, bw = y2 - y1, x2 - x1
        return (max(0, int(x1 - 0.1 * bw)), max(0, int(y1 - 0.4 * bh)), min(w, int(x2 + 0.1 * bw)), min(h, int(y2)))


class SeatbeltRule(SpecialistRule):
    code, label, target_type = "no_seatbelt", "No seat belt", "car"
    requires = "trained seat-belt model with a 'no seatbelt' class and a camera that sees the cabin"

    def _roi(self, t, w, h):
        x1, y1, x2, y2 = t.box
        return (max(0, int(x1)), max(0, int(y1)), min(w, int(x2)), min(h, int(y1 + 0.65 * (y2 - y1))))


# ----------------------------------------------------------------------------- engine
class RuleEngine:
    RULES = {"red_light": RedLightRule, "wrong_way": WrongWayRule, "restricted_zone": RestrictedZoneRule,
             "overspeed": OverspeedRule, "helmet": HelmetRule, "seatbelt": SeatbeltRule}

    def __init__(self, violations_cfg: Dict[str, Any]):
        self.rules: Dict[str, Rule] = {k: cls(violations_cfg.get(k, {})) for k, cls in self.RULES.items()}
        self.signal = SignalSource((violations_cfg.get("red_light") or {}).get("signal"))

    def status(self) -> List[Dict[str, Any]]:
        return [{"key": k, "code": r.code, "label": r.label, "enabled": r.enabled, "reason": r.reason,
                 "requires": r.requires} for k, r in self.rules.items()]

    def evaluate(self, ctx: RuleContext, tracks: Sequence[TrackState]) -> List[ViolationCandidate]:
        out: List[ViolationCandidate] = []
        for rule in self.rules.values():
            if rule.enabled:
                out.extend(rule.evaluate(ctx, tracks))
        return out

    def push_speed_reading(self, kmh: float) -> bool:
        r = self.rules["overspeed"]
        if r.enabled and r.cfg.get("mode") == "external":
            r.push_reading(kmh)
            return True
        return False
