"""Pipeline configuration (plain dicts <-> dataclass) with validation. No Django imports."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field, fields
from typing import Any, Dict, List

DEFAULT_ANPR = {
    "enabled": False,            # needs a plate-detector model; see docs/AI_MODEL_SETUP.md
    "plate_model_path": "",
    "ocr_engine": "easyocr",     # easyocr | paddleocr
    "gpu": False,
    "det_conf": 0.25,
    "min_ocr_conf": 0.30,
    "min_vehicle_area_frac": 0.01,   # vehicle box must cover this fraction of the frame to try OCR
    "max_attempts_per_track": 6,
    "interval_frames": 8,
    "max_reads_per_frame": 2,
}

DEFAULT_VIOLATIONS: Dict[str, Dict[str, Any]] = {
    "red_light": {"enabled": False, "stop_line": [], "direction": "any",
                  "signal": {"mode": "disabled", "state": "unknown", "timeline": [],
                             "cycle": {"red_s": 30, "yellow_s": 3, "green_s": 30, "offset_s": 0}}},
    "wrong_way": {"enabled": False, "allowed_vector": [], "min_displacement_frac": 0.06,
                  "angle_threshold_deg": 120, "confirm_frames": 5,
                  "vehicle_types": ["car", "motorcycle", "bus", "truck", "auto"]},
    "restricted_zone": {"enabled": False, "polygon": [], "vehicle_types": [], "min_frames": 8},
    "overspeed": {"enabled": False, "limit_kmh": 50, "tolerance_kmh": 3, "min_track_seconds": 1.0,
                  "mode": "none",   # homography | gates | external
                  "homography": {"image_points": [], "world_points_m": []},
                  "gates": {"line_a": [], "line_b": [], "distance_m": 0},
                  "external": {"trigger_line": [], "max_reading_age_s": 3.0}},
    "helmet": {"enabled": False, "model_path": "", "violation_classes": ["no_helmet", "without_helmet", "no helmet"],
               "conf": 0.45, "confirm_hits": 3, "interval_frames": 6},
    "seatbelt": {"enabled": False, "model_path": "", "violation_classes": ["no_seatbelt", "without_seatbelt", "no seatbelt"],
                 "conf": 0.45, "confirm_hits": 3, "interval_frames": 8},
}


@dataclass
class PipelineConfig:
    detector_backend: str = "yolo-bytetrack"   # yolo-bytetrack | yolo-iou | motion (diagnostic only)
    model_path: str = "yolov8n.pt"
    tracker_yaml: str = "bytetrack.yaml"
    confidence: float = 0.35
    iou: float = 0.5
    imgsz: int = 640
    device: str = ""
    max_frame_width: int = 960
    frame_stride: int = 1
    count_reference: str = "bottom"            # bottom | center
    counting_lines: List[Dict[str, Any]] = field(default_factory=list)
    lanes: List[Dict[str, Any]] = field(default_factory=list)
    detection_interval_s: float = 1.0
    track_timeout_frames: int = 45
    anpr: Dict[str, Any] = field(default_factory=lambda: copy.deepcopy(DEFAULT_ANPR))
    violations: Dict[str, Any] = field(default_factory=lambda: copy.deepcopy(DEFAULT_VIOLATIONS))
    annotate: bool = True
    motion_min_area_frac: float = 0.002

    @classmethod
    def from_dict(cls, data: Dict[str, Any] | None) -> "PipelineConfig":
        data = data or {}
        known = {f.name for f in fields(cls)}
        kwargs = {k: v for k, v in data.items() if k in known and k not in ("anpr", "violations")}
        cfg = cls(**kwargs)
        cfg.anpr = {**copy.deepcopy(DEFAULT_ANPR), **(data.get("anpr") or {})}
        merged = copy.deepcopy(DEFAULT_VIOLATIONS)
        for name, rule in (data.get("violations") or {}).items():
            if name in merged and isinstance(rule, dict):
                for k, v in rule.items():
                    if isinstance(merged[name].get(k), dict) and isinstance(v, dict):
                        merged[name][k] = {**merged[name][k], **v}
                    else:
                        merged[name][k] = v
        cfg.violations = merged
        return cfg

    def to_dict(self) -> Dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


def _is_pt(p) -> bool:
    return (isinstance(p, (list, tuple)) and len(p) == 2
            and all(isinstance(v, (int, float)) for v in p) and all(0.0 <= v <= 1.0 for v in p))


def validate_config(data: Dict[str, Any]) -> List[str]:
    """Return human-readable problems with a (camera/job) configuration dict. Empty list = OK."""
    errs: List[str] = []
    if not isinstance(data, dict):
        return ["Configuration must be a JSON object."]
    try:
        cfg = PipelineConfig.from_dict(data)
    except TypeError as exc:
        return [f"Invalid configuration: {exc}"]
    if cfg.detector_backend not in ("yolo-bytetrack", "yolo-iou", "motion"):
        errs.append("detector_backend must be yolo-bytetrack, yolo-iou or motion.")
    if not 0.01 <= cfg.confidence <= 0.99:
        errs.append("confidence must be between 0.01 and 0.99.")
    if cfg.frame_stride < 1 or cfg.frame_stride > 30:
        errs.append("frame_stride must be between 1 and 30.")
    if cfg.max_frame_width < 160 or cfg.max_frame_width > 3840:
        errs.append("max_frame_width must be between 160 and 3840.")
    if cfg.count_reference not in ("bottom", "center"):
        errs.append("count_reference must be 'bottom' or 'center'.")
    names = set()
    for i, ln in enumerate(cfg.counting_lines):
        pts = ln.get("points", [])
        if not (isinstance(pts, list) and len(pts) == 2 and all(_is_pt(p) for p in pts)):
            errs.append(f"counting_lines[{i}].points must be two [x, y] pairs in the range 0..1.")
        nm = ln.get("name") or f"line{i + 1}"
        if nm in names:
            errs.append(f"Duplicate counting line name '{nm}'.")
        names.add(nm)
    for i, ln in enumerate(cfg.lanes):
        poly = ln.get("polygon", [])
        if not (isinstance(poly, list) and len(poly) >= 3 and all(_is_pt(p) for p in poly)):
            errs.append(f"lanes[{i}].polygon needs at least 3 [x, y] points in the range 0..1.")
    v = cfg.violations
    rl = v["red_light"]
    if rl["enabled"]:
        if not (len(rl["stop_line"]) == 2 and all(_is_pt(p) for p in rl["stop_line"])):
            errs.append("red_light: stop_line must be two [x, y] points (0..1).")
        if rl["signal"].get("mode") not in ("manual", "external", "timeline", "cycle"):
            errs.append("red_light: signal.mode must be manual, external, timeline or cycle "
                        "(the rule cannot run without a signal-state source).")
    ww = v["wrong_way"]
    if ww["enabled"] and not (len(ww["allowed_vector"]) == 2 and all(isinstance(x, (int, float)) for x in ww["allowed_vector"])
                              and any(ww["allowed_vector"])):
        errs.append("wrong_way: allowed_vector must be a non-zero [dx, dy] direction of legal travel.")
    rz = v["restricted_zone"]
    if rz["enabled"] and not (len(rz["polygon"]) >= 3 and all(_is_pt(p) for p in rz["polygon"])):
        errs.append("restricted_zone: polygon needs at least 3 points (0..1).")
    os_ = v["overspeed"]
    if os_["enabled"]:
        if os_["mode"] == "homography":
            h = os_["homography"]
            if not (len(h["image_points"]) == 4 and all(_is_pt(p) for p in h["image_points"]) and len(h["world_points_m"]) == 4):
                errs.append("overspeed/homography: need 4 image_points (0..1) and 4 world_points_m (metres).")
        elif os_["mode"] == "gates":
            g = os_["gates"]
            if not (len(g["line_a"]) == 2 and len(g["line_b"]) == 2 and g["distance_m"] > 0):
                errs.append("overspeed/gates: need line_a, line_b (2 points each) and a measured distance_m > 0.")
        elif os_["mode"] == "external":
            if len(os_["external"]["trigger_line"]) != 2:
                errs.append("overspeed/external: trigger_line (2 points) is required.")
        else:
            errs.append("overspeed: mode must be homography, gates or external (calibration is mandatory).")
    for key in ("helmet", "seatbelt"):
        if v[key]["enabled"] and not v[key]["model_path"]:
            errs.append(f"{key}: model_path is required (no generic model can detect this).")
    return errs
