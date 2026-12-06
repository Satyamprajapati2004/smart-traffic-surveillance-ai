"""Builds the effective pipeline configuration: system defaults < camera config < per-job overrides."""
import copy
from typing import Any, Dict, Optional

from django.conf import settings

from ..pipeline.config import PipelineConfig, validate_config
from ..pipeline.models import resolve_model_path
from .settings_store import all_settings


def _deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def default_camera_config() -> Dict[str, Any]:
    """Template shown in the camera form. Coordinates are normalised 0..1 (x right, y down)."""
    return {
        "counting_lines": [{"name": "main", "points": [[0.05, 0.6], [0.95, 0.6]], "invert": False}],
        "lanes": [],
        "violations": {
            "red_light": {"enabled": False, "stop_line": [], "signal": {"mode": "disabled"}},
            "wrong_way": {"enabled": False, "allowed_vector": []},
            "restricted_zone": {"enabled": False, "polygon": []},
            "overspeed": {"enabled": False, "mode": "none", "limit_kmh": 50},
            "helmet": {"enabled": False}, "seatbelt": {"enabled": False},
        },
        "anpr": {"enabled": True},
    }


def build_config(camera=None, overrides: Optional[dict] = None) -> Dict[str, Any]:
    s = all_settings()
    base: Dict[str, Any] = {
        "detector_backend": settings.DETECTOR_BACKEND, "model_path": settings.TRAFFIC_MODEL_PATH,
        "confidence": s["confidence"], "frame_stride": s["frame_stride"], "max_frame_width": s["max_frame_width"],
        "detection_interval_s": s["detection_interval_s"], "device": settings.TRAFFIC_DEVICE,
        "anpr": {"plate_model_path": settings.PLATE_MODEL_PATH, "ocr_engine": settings.OCR_ENGINE,
                 "min_ocr_conf": s["ocr_min_confidence"], "enabled": bool(settings.PLATE_MODEL_PATH)},
        "violations": {"helmet": {"model_path": settings.HELMET_MODEL_PATH},
                       "seatbelt": {"model_path": settings.SEATBELT_MODEL_PATH}},
    }
    cfg = _deep_merge(base, (camera.config if camera else {}) or {})
    cfg = _deep_merge(cfg, overrides or {})
    # ANPR can only be enabled when a plate model is actually configured
    if not cfg["anpr"].get("plate_model_path"):
        cfg["anpr"]["enabled"] = False
    return cfg


def model_status() -> list:
    """Availability report for the Settings page / verify_setup (no heavy model loading)."""
    import importlib.util as iu
    rows = []

    def has(mod):
        try:
            return iu.find_spec(mod) is not None
        except Exception:
            return False

    def model_row(name, path, required_for):
        ok = bool(path) and bool(resolve_model_path(path))
        rows.append({"name": name, "path": path or "(not set)", "ok": ok, "required_for": required_for,
                     "note": "" if ok else ("Not configured" if not path else "File not found")})

    rows.append({"name": "ultralytics (YOLO + ByteTrack)", "path": "pip package", "ok": has("ultralytics"),
                 "required_for": "Vehicle detection & tracking", "note": "" if has("ultralytics") else "pip install ultralytics"})
    model_row("Vehicle detector weights", settings.TRAFFIC_MODEL_PATH, "Vehicle detection")
    model_row("Number-plate detector weights", settings.PLATE_MODEL_PATH, "ANPR")
    ocr = settings.OCR_ENGINE
    rows.append({"name": f"OCR engine ({ocr})", "path": "pip package", "ok": has("easyocr" if ocr == "easyocr" else "paddleocr"),
                 "required_for": "ANPR text reading", "note": ""})
    model_row("Helmet model weights", settings.HELMET_MODEL_PATH, "Helmet violation")
    model_row("Seat-belt model weights", settings.SEATBELT_MODEL_PATH, "Seat-belt violation")
    rows.append({"name": "celery + redis packages", "path": "pip package", "ok": has("celery") and has("redis"),
                 "required_for": "Background processing (USE_CELERY=1)", "note": "Optional"})
    rows.append({"name": "reportlab", "path": "pip package", "ok": has("reportlab"), "required_for": "PDF reports", "note": ""})
    return rows
