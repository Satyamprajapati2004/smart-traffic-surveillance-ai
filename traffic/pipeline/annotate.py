"""Drawing helpers for annotated frames and evidence images."""
from __future__ import annotations

from typing import Any, Dict, Sequence

from .geometry import denorm

COLORS = {"car": (255, 160, 40), "motorcycle": (60, 200, 255), "bus": (80, 220, 120), "truck": (80, 120, 255),
          "bicycle": (200, 120, 255), "auto": (0, 215, 255)}


def draw_overlay(frame, tracks: Sequence, cfg, counts: Dict[str, Any], fps: float = 0.0, label: str = "") -> None:
    import cv2
    h, w = frame.shape[:2]
    for ln in cfg.counting_lines:
        a, b = (tuple(int(v) for v in p) for p in denorm(ln["points"], w, h))
        cv2.line(frame, a, b, (0, 255, 255), 2)
        c = counts["lines"].get(ln.get("name"), {"in": 0, "out": 0}) if counts else {"in": 0, "out": 0}
        cv2.putText(frame, f"{ln.get('name', '')} in:{c['in']} out:{c['out']}", (a[0] + 4, max(14, a[1] - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1, cv2.LINE_AA)
    overlay = frame.copy()
    for ln in cfg.lanes:
        pts = [(int(x), int(y)) for x, y in denorm(ln["polygon"], w, h)]
        cv2.polylines(frame, [__import__("numpy").array(pts)], True, (255, 200, 0), 1)
    rz = cfg.violations.get("restricted_zone", {})
    if rz.get("enabled") and len(rz.get("polygon", [])) >= 3:
        pts = __import__("numpy").array([(int(x), int(y)) for x, y in denorm(rz["polygon"], w, h)])
        cv2.fillPoly(overlay, [pts], (0, 0, 200))
        cv2.addWeighted(overlay, 0.2, frame, 0.8, 0, frame)
    sl = cfg.violations.get("red_light", {}).get("stop_line", [])
    if cfg.violations.get("red_light", {}).get("enabled") and len(sl) == 2:
        a, b = (tuple(int(v) for v in p) for p in denorm(sl, w, h))
        cv2.line(frame, a, b, (0, 0, 255), 2)
    for t in tracks:
        x1, y1, x2, y2 = (int(v) for v in t.box)
        col = COLORS.get(t.vehicle_type, (255, 255, 255))
        cv2.rectangle(frame, (x1, y1), (x2, y2), col, 2)
        text = f"#{t.track_id} {t.vehicle_type} {t.conf:.2f}" + (f" {t.plate_text}" if t.plate_text else "")
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        cv2.rectangle(frame, (x1, max(0, y1 - th - 6)), (x1 + tw + 4, y1), col, -1)
        cv2.putText(frame, text, (x1 + 2, max(th, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
        cv2.circle(frame, (int(t.point[0]), int(t.point[1])), 3, (0, 0, 255), -1)
    tin, tout = (counts or {}).get("total_in", 0), (counts or {}).get("total_out", 0)
    hud = f"{label}  IN {tin}  OUT {tout}  ACTIVE {len(tracks)}  FPS {fps:.1f}"
    cv2.rectangle(frame, (0, 0), (min(w, 12 + 9 * len(hud)), 24), (30, 20, 10), -1)
    cv2.putText(frame, hud, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)


def render_evidence(raw_frame, track, banner: str, quality: int = 90) -> bytes:
    """Evidence image: clean frame with only the offending vehicle highlighted and a banner."""
    import cv2
    img = raw_frame.copy()
    x1, y1, x2, y2 = (int(v) for v in track.box)
    cv2.rectangle(img, (x1, y1), (x2, y2), (0, 0, 255), 3)
    h, w = img.shape[:2]
    cv2.rectangle(img, (0, h - 26), (w, h), (20, 20, 20), -1)
    cv2.putText(img, banner[:int(w / 8)], (6, h - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    return buf.tobytes() if ok else b""


def encode_jpg(img, quality: int = 85) -> bytes:
    import cv2
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    return buf.tobytes() if ok else b""
