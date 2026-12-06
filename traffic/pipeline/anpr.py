"""Automatic Number Plate Recognition: plate detector + OCR + Indian plate normalisation."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

from .models import ModelUnavailable, load_yolo, resolve_model_path

INDIAN_STATE_CODES = {
    "AN", "AP", "AR", "AS", "BR", "CG", "CH", "DD", "DL", "DN", "GA", "GJ", "HP", "HR", "JH", "JK", "KA", "KL",
    "LA", "LD", "MH", "ML", "MN", "MP", "MZ", "NL", "OD", "OR", "PB", "PY", "RJ", "SK", "TN", "TR", "TS", "TG",
    "UK", "UA", "UP", "WB",
}
_TO_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B", "4": "A", "7": "T"}
_TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8", "G": "6", "T": "7", "A": "4"}


@dataclass
class PlateParse:
    text: str
    valid: bool
    fmt: str            # "standard", "bh-series" or "unrecognized"
    state: str = ""
    corrections: int = 0


def clean_plate(raw: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (raw or "").upper())


def _fix(chars: str, table: dict, want_letters: bool) -> Optional[Tuple[str, int]]:
    out, n = [], 0
    for c in chars:
        ok = c.isalpha() if want_letters else c.isdigit()
        if ok:
            out.append(c)
        elif c in table:
            out.append(table[c])
            n += 1
        else:
            return None
    return "".join(out), n


def _parse_bh(s: str) -> Optional[PlateParse]:
    if not 9 <= len(s) <= 10:
        return None
    yy = _fix(s[:2], _TO_DIGIT, False)
    bh = s[2:4]
    if bh in ("8H", "BN"):  # frequent OCR confusions for "BH"
        bh = "BH"
    num = _fix(s[4:8], _TO_DIGIT, False)
    suf = _fix(s[8:], _TO_LETTER, True)
    if yy and bh == "BH" and num and suf and 1 <= len(suf[0]) <= 2:
        text = f"{yy[0]}BH{num[0]}{suf[0]}"
        return PlateParse(text, True, "bh-series", "BH", yy[1] + num[1] + suf[1] + (0 if s[2:4] == "BH" else 1))
    return None


def parse_indian_plate(raw: str) -> PlateParse:
    """Normalise OCR text and validate it against Indian registration formats.

    Standard: SS NN [AAA] NNNN (state code, 1-2 digit RTO, 0-3 series letters, 4 digits).
    BH series: NN BH NNNN A[A].
    Character confusions (O/0, I/1, S/5, B/8 ...) are corrected position-wise. A valid state
    code is required, so a random string is never reported as a valid plate.
    """
    s = clean_plate(raw)
    if len(s) < 8 or len(s) > 11:
        return PlateParse(s, False, "unrecognized")
    bh = _parse_bh(s)
    if bh and bh.corrections <= 2:
        return bh
    head = _fix(s[:2], _TO_LETTER, True)
    tail = _fix(s[-4:], _TO_DIGIT, False)
    mid = s[2:-4]
    if (not head or not tail or head[0] not in INDIAN_STATE_CODES or not 1 <= len(mid) <= 5
            or head[1] > 1 or tail[1] > 1):  # more than one confusable character in a block = unreliable
        return PlateParse(s, False, "unrecognized")
    best = None
    for k in (2, 1):
        if len(mid) < k:
            continue
        rto, series = _fix(mid[:k], _TO_DIGIT, False), _fix(mid[k:], _TO_LETTER, True)
        if not rto or not series or len(series[0]) > 3:
            continue
        cost = rto[1] + series[1]
        if best is None or cost < best[0]:
            best = (cost, rto[0], series[0])
    if not best:
        return PlateParse(s, False, "unrecognized")
    if head[1] + tail[1] + best[0] > 2:
        return PlateParse(s, False, "unrecognized")
    text = f"{head[0]}{best[1]}{best[2]}{tail[0]}"
    return PlateParse(text, True, "standard", head[0], head[1] + tail[1] + best[0])


def format_plate(text: str) -> str:
    """Human-readable spacing, e.g. MH12AB1234 -> MH 12 AB 1234."""
    m = re.match(r"^([A-Z]{2})(\d{1,2})([A-Z]{0,3})(\d{4})$", text)
    return " ".join(g for g in m.groups() if g) if m else text


# ---------------------------------------------------------------- OCR engines
class OcrEngine:
    name = "base"

    def read(self, image) -> Tuple[str, float]:  # pragma: no cover - interface
        raise NotImplementedError


class EasyOcrEngine(OcrEngine):
    name = "easyocr"

    def __init__(self, gpu: bool = False):
        try:
            import easyocr
        except Exception as exc:
            raise ModelUnavailable(f"EasyOCR is not installed/importable ({exc}). Run: pip install easyocr") from exc
        try:
            self.reader = easyocr.Reader(["en"], gpu=gpu, verbose=False)
        except Exception as exc:
            raise ModelUnavailable(
                f"EasyOCR could not load its language model ({exc}). The first run downloads ~100 MB; "
                "see docs/AI_MODEL_SETUP.md for offline setup.") from exc

    def read(self, image) -> Tuple[str, float]:
        res = self.reader.readtext(image, allowlist="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", detail=1, paragraph=False)
        if not res:
            return "", 0.0
        res = sorted(res, key=lambda r: min(p[0] for p in r[0]))
        return "".join(r[1] for r in res), float(sum(r[2] for r in res) / len(res))


class PaddleOcrEngine(OcrEngine):
    name = "paddleocr"

    def __init__(self, gpu: bool = False):
        try:
            from paddleocr import PaddleOCR
        except Exception as exc:
            raise ModelUnavailable(f"PaddleOCR is not installed ({exc}). See docs/AI_MODEL_SETUP.md.") from exc
        try:
            self.ocr = PaddleOCR(lang="en", use_angle_cls=False)
        except Exception as exc:
            raise ModelUnavailable(f"PaddleOCR failed to initialise: {exc}") from exc

    def read(self, image) -> Tuple[str, float]:
        try:
            res = self.ocr.ocr(image)
        except Exception:
            return "", 0.0
        items: List[Tuple[float, str, float]] = []
        for page in res or []:
            for line in page or []:
                try:
                    pts, (txt, conf) = line[0], line[1]
                    items.append((min(p[0] for p in pts), txt, float(conf)))
                except Exception:
                    continue
        if not items:
            return "", 0.0
        items.sort()
        return "".join(i[1] for i in items), sum(i[2] for i in items) / len(items)


def build_ocr(name: str, gpu: bool = False) -> OcrEngine:
    if name == "paddleocr":
        return PaddleOcrEngine(gpu)
    return EasyOcrEngine(gpu)


def preprocess_plate(img):
    """Upscale + CLAHE contrast to help OCR on small, low-contrast plates."""
    import cv2
    h, w = img.shape[:2]
    if h < 64:
        scale = 64.0 / max(h, 1)
        img = cv2.resize(img, (max(1, int(w * scale)), 64), interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    return cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(gray)


@dataclass
class PlateReading:
    raw_text: str
    parse: PlateParse
    ocr_conf: float
    crop: Any
    box_in_frame: Tuple[int, int, int, int]

    @property
    def score(self) -> float:
        return self.ocr_conf * (1.0 if self.parse.valid else 0.5)


class PlateRecognizer:
    """Runs a dedicated plate-detection model on a vehicle crop, then OCR on the plate crop.

    `plate_detector` and `ocr` can be injected (used by unit tests); otherwise they are loaded lazily.
    """

    def __init__(self, plate_model_path: str = "", ocr_engine: str = "easyocr", det_conf: float = 0.25,
                 min_ocr_conf: float = 0.3, gpu: bool = False, plate_detector=None, ocr: OcrEngine | None = None):
        self.plate_model_path, self.ocr_name, self.det_conf = plate_model_path, ocr_engine, det_conf
        self.min_ocr_conf, self.gpu = min_ocr_conf, gpu
        self._det, self._ocr = plate_detector, ocr
        self.reason = ""
        if plate_detector is None:
            if not plate_model_path:
                self.reason = "No plate-detector model configured (anpr.plate_model_path / PLATE_MODEL_PATH)."
            elif not resolve_model_path(plate_model_path):
                self.reason = f"Plate model '{plate_model_path}' not found."
        self._load_error = ""

    @property
    def available(self) -> bool:
        return not self.reason and not self._load_error

    def _ensure(self) -> bool:
        if self._load_error or self.reason:
            return False
        try:
            if self._det is None:
                self._det = load_yolo(self.plate_model_path, "number-plate model")
            if self._ocr is None:
                self._ocr = build_ocr(self.ocr_name, self.gpu)
        except ModelUnavailable as exc:
            self._load_error = str(exc)
            self.reason = self._load_error
            return False
        return True

    def _detect_plates(self, crop) -> List[Tuple[float, Tuple[int, int, int, int]]]:
        res = self._det.predict(crop, conf=self.det_conf, verbose=False)[0]
        out = []
        for b in getattr(res, "boxes", None) or []:
            x1, y1, x2, y2 = (int(v) for v in b.xyxy[0].tolist())
            out.append((float(b.conf[0].item()), (x1, y1, x2, y2)))
        return sorted(out, reverse=True)[:2]

    def read(self, frame, vehicle_box) -> Optional[PlateReading]:
        if not self._ensure():
            return None
        H, W = frame.shape[:2]
        x1, y1, x2, y2 = (int(v) for v in vehicle_box)
        pad_x, pad_y = int((x2 - x1) * 0.05), int((y2 - y1) * 0.05)
        ox, oy = max(0, x1 - pad_x), max(0, y1 - pad_y)
        crop = frame[oy:min(H, y2 + pad_y), ox:min(W, x2 + pad_x)]
        if crop.size == 0:
            return None
        best: Optional[PlateReading] = None
        for _conf, (px1, py1, px2, py2) in self._detect_plates(crop):
            px1, py1 = max(0, px1 - 3), max(0, py1 - 3)
            plate = crop[py1:py2 + 3, px1:px2 + 3]
            if plate.size == 0:
                continue
            for variant in (plate, preprocess_plate(plate)):
                text, conf = self._ocr.read(variant)
                if not text or conf < self.min_ocr_conf:
                    continue
                reading = PlateReading(text, parse_indian_plate(text), conf, plate,
                                       (ox + px1, oy + py1, ox + px2, oy + py2))
                if best is None or reading.score > best.score:
                    best = reading
        return best
