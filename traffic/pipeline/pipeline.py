"""TrafficPipeline: detection -> tracking -> counting -> ANPR -> violations -> annotation -> events."""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

from .annotate import draw_overlay, encode_jpg, render_evidence
from .anpr import PlateRecognizer, format_plate
from .config import PipelineConfig
from .counting import LineCounter
from .detector import BaseDetector, build_detector
from .geometry import box_area, box_bottom_center, box_center, point_in_polygon, denorm
from .sinks import EventSink
from .types import (CountEvent, DetectionSample, FrameResult, PlateEvent, TrackState, ViolationEvent)
from .violations import RuleContext, RuleEngine


class TrafficPipeline:
    def __init__(self, cfg: PipelineConfig, detector: Optional[BaseDetector] = None,
                 plates: Optional[PlateRecognizer] = None, rules: Optional[RuleEngine] = None,
                 sink: Optional[EventSink] = None, camera_name: str = "",
                 time_base: Optional[datetime] = None, clock: Optional[Callable[[], datetime]] = None):
        self.cfg = cfg
        self.detector = detector or build_detector(cfg)
        self.sink = sink or EventSink()
        self.camera_name = camera_name
        self.time_base = time_base
        self.clock = clock or datetime.now
        self.counter = LineCounter(cfg.counting_lines, cfg.lanes)
        self.rules = rules or RuleEngine(cfg.violations)
        if plates is None and cfg.anpr.get("enabled"):
            a = cfg.anpr
            plates = PlateRecognizer(a.get("plate_model_path", ""), a.get("ocr_engine", "easyocr"),
                                     float(a.get("det_conf", 0.25)), float(a.get("min_ocr_conf", 0.3)), bool(a.get("gpu")))
        self.plates = plates
        self.tracks: Dict[int, TrackState] = {}
        self.unique_tracks = 0
        self.plate_reads = 0
        self.violation_count = 0
        self.size = (0, 0)
        self.fps = 0.0
        if self.plates is not None and not self.plates.available and self.plates.reason:
            self.sink.on_log("warning", f"ANPR disabled: {self.plates.reason}")
        for st in self.rules.status():
            if cfg.violations.get(st["key"], {}).get("enabled") and not st["enabled"]:
                self.sink.on_log("warning", f"Violation rule '{st['label']}' disabled: {st['reason']}")

    # ------------------------------------------------------------------ helpers
    def wall_time(self, ts: float) -> datetime:
        return self.time_base + timedelta(seconds=ts) if self.time_base else self.clock()

    def _ref_point(self, box):
        return box_bottom_center(box) if self.cfg.count_reference == "bottom" else box_center(box)

    def status(self) -> Dict[str, Any]:
        return {"rules": self.rules.status(),
                "anpr": {"enabled": bool(self.plates and self.plates.available),
                         "reason": (self.plates.reason if self.plates else "ANPR not enabled in configuration.")},
                "detector": self.detector.name}

    def snapshot(self) -> Dict[str, Any]:
        snap = self.counter.snapshot()
        snap.update({"active": len(self.tracks), "unique": self.unique_tracks, "plates": self.plate_reads,
                     "violations": self.violation_count})
        return snap

    # ------------------------------------------------------------------ main step
    def process_frame(self, frame, frame_no: int, ts: float) -> FrameResult:
        import cv2
        t0 = time.perf_counter()
        h, w = frame.shape[:2]
        if w > self.cfg.max_frame_width:
            scale = self.cfg.max_frame_width / float(w)
            frame = cv2.resize(frame, (self.cfg.max_frame_width, int(h * scale)), interpolation=cv2.INTER_AREA)
            h, w = frame.shape[:2]
        self.size = (w, h)
        raw = frame.copy() if self.cfg.annotate else frame
        dets = self.detector.process(frame)

        seen: List[TrackState] = []
        for d in dets:
            if d.track_id is None:
                continue
            pt = self._ref_point(d.box)
            t = self.tracks.get(d.track_id)
            if t is None:
                t = TrackState(d.track_id, d.vehicle_type, d.box, d.conf, frame_no, ts, frame_no, ts, pt)
                self.tracks[d.track_id] = t
                self.unique_tracks += 1
                t.update(d, frame_no, ts, pt)
                t.prev_point = None
                self.sink.on_track_open(t)
            else:
                t.update(d, frame_no, ts, pt)
            t.lane = self.counter.lane_of(pt, self.size) or t.lane
            seen.append(t)

        for t in seen:
            for ev in self.counter.update(t.track_id, t.vehicle_type, t.prev_point, t.point, self.size, frame_no, ts, t.lane):
                self.sink.on_count(ev)
            if ts - t.last_sample_ts >= self.cfg.detection_interval_s:
                t.last_sample_ts = ts
                self.sink.on_detection(DetectionSample(t.track_id, t.vehicle_type, t.conf, t.box, frame_no, ts, t.lane))

        self._run_anpr(frame, seen, frame_no, ts)
        self._run_violations(frame, raw, seen, frame_no, ts)

        for tid in [k for k, t in self.tracks.items() if frame_no - t.last_frame > self.cfg.track_timeout_frames]:
            self.sink.on_track_close(self.tracks.pop(tid))

        counts = self.snapshot()
        latency = (time.perf_counter() - t0) * 1000.0
        if self.cfg.annotate:
            draw_overlay(frame, seen, self.cfg, counts, self.fps, self.camera_name)
        return FrameResult(frame, seen, counts, latency, frame_no)

    # ------------------------------------------------------------------ ANPR
    def _run_anpr(self, frame, tracks: List[TrackState], frame_no: int, ts: float) -> None:
        if not self.plates or not self.plates.available:
            return
        a = self.cfg.anpr
        h, w = frame.shape[:2]
        budget = int(a.get("max_reads_per_frame", 2))
        min_area = float(a.get("min_vehicle_area_frac", 0.01)) * w * h
        for t in sorted(tracks, key=lambda x: -box_area(x.box)):
            if budget <= 0:
                break
            if (t.ocr_attempts >= int(a.get("max_attempts_per_track", 6)) or box_area(t.box) < min_area
                    or frame_no - t.last_ocr_frame < int(a.get("interval_frames", 8))):
                continue
            budget -= 1
            self._read_plate(frame, t, frame_no, ts)

    def _read_plate(self, frame, t: TrackState, frame_no: int, ts: float) -> None:
        t.ocr_attempts += 1
        t.last_ocr_frame = frame_no
        try:
            reading = self.plates.read(frame, t.box)
        except Exception as exc:  # OCR/model failure must never stop the stream
            self.sink.on_log("error", f"ANPR failure on track {t.track_id}: {exc}")
            return
        if not reading:
            if not self.plates.available and not getattr(self, "_anpr_fail_logged", False):
                self._anpr_fail_logged = True
                self.sink.on_log("error", f"ANPR disabled: {self.plates.reason}")
            return
        key = reading.parse.text
        cand = t.plate_candidates.setdefault(key, {"count": 0, "best": 0.0, "valid": float(reading.parse.valid)})
        cand["count"] += 1
        improved = reading.ocr_conf > cand["best"] + 0.05 or cand["count"] == 1
        cand["best"] = max(cand["best"], reading.ocr_conf)
        best_key = max(t.plate_candidates, key=lambda k: (t.plate_candidates[k]["valid"], t.plate_candidates[k]["count"],
                                                          t.plate_candidates[k]["best"]))
        t.plate_text = best_key if t.plate_candidates[best_key]["valid"] else t.plate_text
        t.plate_conf = t.plate_candidates[best_key]["best"]
        t.plate_valid = bool(t.plate_candidates[best_key]["valid"])
        if improved:
            self.plate_reads += 1 if cand["count"] == 1 else 0
            self.sink.on_plate(PlateEvent(t.track_id, key, reading.raw_text, reading.ocr_conf, reading.parse.valid,
                                          reading.parse.fmt, encode_jpg(reading.crop), frame_no, ts))

    # ------------------------------------------------------------------ violations
    def _run_violations(self, frame, raw, tracks, frame_no, ts) -> None:
        ctx = RuleContext(frame, self.size[0], self.size[1], frame_no, ts, self.rules.signal)
        for cand in self.rules.evaluate(ctx, tracks):
            t = self.tracks.get(int(cand.track_id))
            if t is None:
                continue
            if not t.plate_text and self.plates and self.plates.available and t.ocr_attempts < 12:
                self._read_plate(frame, t, frame_no, ts)
            when = self.wall_time(ts).strftime("%Y-%m-%d %H:%M:%S")
            banner = f"{cand.code.upper()} | {self.camera_name or 'camera'} | {when} | track #{t.track_id} | " \
                     f"{t.plate_text and format_plate(t.plate_text) or 'plate n/a'}"
            self.violation_count += 1
            self.sink.on_violation(ViolationEvent(cand.code, cand.description, t.track_id, t.vehicle_type, cand.confidence,
                                                  t.plate_text, render_evidence(raw, t, banner), frame_no, ts, cand.extra))

    # ------------------------------------------------------------------ shutdown
    def finish(self) -> None:
        for t in list(self.tracks.values()):
            self.sink.on_track_close(t)
        self.tracks.clear()
        self.sink.flush()
