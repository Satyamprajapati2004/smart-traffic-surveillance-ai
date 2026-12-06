"""Model loading helpers shared by detectors, ANPR and specialist classifiers."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional


class ModelUnavailable(RuntimeError):
    """Raised when a model/library needed for a feature is missing. Message is user-facing."""


_OFFICIAL = re.compile(r"^yolo(v?\d+|11|12)[nsmlx]\.pt$", re.I)
BASE_DIR = Path(__file__).resolve().parents[2]


def resolve_model_path(path: str, base_dir: Optional[Path] = None) -> Optional[str]:
    """Return a loadable path/name or None. Official Ultralytics names may be auto-downloaded."""
    if not path:
        return None
    p = Path(path)
    for candidate in ([p] if p.is_absolute() else [(base_dir or BASE_DIR) / p, Path.cwd() / p]):
        if candidate.exists():
            return str(candidate)
    if _OFFICIAL.match(p.name) and p.name == str(p):
        return str(p)  # ultralytics downloads on first use (requires internet)
    return None


def load_yolo(path: str, what: str = "model"):
    try:
        from ultralytics import YOLO
    except Exception as exc:  # ImportError or torch DLL errors on Windows
        raise ModelUnavailable(
            f"The 'ultralytics' package could not be imported ({exc}). Run: pip install ultralytics") from exc
    resolved = resolve_model_path(path)
    if not resolved:
        raise ModelUnavailable(
            f"The {what} file '{path}' was not found. Place the weights in the 'models/' folder and set the "
            f"path in .env (see docs/AI_MODEL_SETUP.md).")
    try:
        return YOLO(resolved)
    except Exception as exc:
        raise ModelUnavailable(f"Could not load {what} '{path}': {exc}") from exc
