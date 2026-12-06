"""Runtime-editable system settings (stored in SystemSetting, defaults from Django settings)."""
from django.conf import settings

from ..models import SystemSetting

# key: (default, caster, label, help)
DEFINITIONS = {
    "confidence": (lambda: settings.TRAFFIC_CONFIDENCE, float, "Detection confidence threshold", "0.05 - 0.95"),
    "frame_stride": (lambda: 1, int, "Process every Nth frame", "1 = every frame; higher = faster, less accurate"),
    "max_frame_width": (lambda: 960, int, "Max processing width (px)", "Frames wider than this are downscaled"),
    "detection_interval_s": (lambda: 1.0, float, "Detection record interval (s)", "How often a tracked vehicle is stored"),
    "max_live_cameras": (lambda: settings.MAX_LIVE_CAMERAS, int, "Max simultaneous live cameras", "Each camera loads its own model"),
    "live_target_fps": (lambda: settings.LIVE_TARGET_FPS, float, "Live processing FPS cap", "Limits CPU/GPU use"),
    "ocr_min_confidence": (lambda: 0.30, float, "Minimum OCR confidence", "Reads below this are discarded"),
}


def get_setting(key):
    default, cast, _l, _h = DEFINITIONS[key]
    row = SystemSetting.objects.filter(key=key).first()
    if row and row.value != "":
        try:
            return cast(row.value)
        except (TypeError, ValueError):
            pass
    return default()


def all_settings():
    return {k: get_setting(k) for k in DEFINITIONS}


def set_setting(key, value):
    if key not in DEFINITIONS:
        raise KeyError(key)
    SystemSetting.objects.update_or_create(key=key, defaults={"value": str(value)})
