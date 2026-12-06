"""Vehicle detectors. Each exposes process(frame) -> list[Detection] with track_id filled in."""
from __future__ import annotations

from typing import Dict, List, Optional

from .config import PipelineConfig
from .models import ModelUnavailable, load_yolo
from .tracker import IoUTracker
from .types import Detection, normalize_vehicle_type


class BaseDetector:
    name = "base"

    def process(self, frame) -> List[Detection]:  # pragma: no cover - interface
        raise NotImplementedError

    def reset(self) -> None:
        pass


class _YoloMixin:
    def _load(self, cfg: PipelineConfig):
        self.cfg = cfg
        self.model = load_yolo(cfg.model_path, "vehicle detection model")
        names = getattr(self.model, "names", {}) or {}
        self.class_map: Dict[int, str] = {}
        for cid, nm in (names.items() if isinstance(names, dict) else enumerate(names)):
            vt = normalize_vehicle_type(str(nm))
            if vt:
                self.class_map[int(cid)] = vt
        if not self.class_map:
            raise ModelUnavailable(
                "The loaded model has no vehicle classes (car/motorcycle/bus/truck/bicycle/auto). "
                "Use a COCO-trained YOLO model or a custom traffic model.")

    def _convert(self, result, with_ids: bool) -> List[Detection]:
        out: List[Detection] = []
        boxes = getattr(result, "boxes", None)
        if boxes is None:
            return out
        for b in boxes:
            cid = int(b.cls[0].item())
            vt = self.class_map.get(cid)
            if vt is None:
                continue
            tid = None
            if with_ids:
                if b.id is None:
                    continue
                tid = int(b.id[0].item())
            out.append(Detection(tuple(float(v) for v in b.xyxy[0].tolist()), float(b.conf[0].item()), vt,
                                 str(self.model.names.get(cid, "")) if isinstance(self.model.names, dict) else "", tid))
        return out


class YoloByteTrackDetector(_YoloMixin, BaseDetector):
    """YOLO detection + ByteTrack through Ultralytics' tracking API (one model instance per stream)."""
    name = "yolo-bytetrack"

    def __init__(self, cfg: PipelineConfig):
        self._load(cfg)

    def process(self, frame) -> List[Detection]:
        res = self.model.track(frame, persist=True, tracker=self.cfg.tracker_yaml, conf=self.cfg.confidence,
                               iou=self.cfg.iou, imgsz=self.cfg.imgsz, classes=sorted(self.class_map),
                               device=self.cfg.device or None, verbose=False)[0]
        return self._convert(res, with_ids=True)

    def reset(self) -> None:
        try:
            trackers = getattr(self.model.predictor, "trackers", None)
            for t in trackers or []:
                t.reset()
        except Exception:
            pass


class YoloIoUDetector(_YoloMixin, BaseDetector):
    """YOLO detection + the built-in IoU tracker (no ByteTrack dependency)."""
    name = "yolo-iou"

    def __init__(self, cfg: PipelineConfig):
        self._load(cfg)
        self.tracker = IoUTracker()

    def process(self, frame) -> List[Detection]:
        res = self.model.predict(frame, conf=self.cfg.confidence, iou=self.cfg.iou, imgsz=self.cfg.imgsz,
                                 classes=sorted(self.class_map), device=self.cfg.device or None, verbose=False)[0]
        return self.tracker.update(self._convert(res, with_ids=False))

    def reset(self) -> None:
        self.tracker.reset()


class MotionDetector(BaseDetector):
    """DIAGNOSTIC ONLY: background-subtraction blob detector (no AI, no vehicle classification).

    Useful for checking the counting/tracking/violation plumbing on a fixed camera without model
    weights. All blobs are reported as type 'auto' (unclassified). Never use for real analytics.
    """
    name = "motion"

    def __init__(self, cfg: PipelineConfig):
        import cv2
        self.cv2 = cv2
        self.cfg = cfg
        self.bg = cv2.createBackgroundSubtractorMOG2(history=120, varThreshold=36, detectShadows=True)
        self.tracker = IoUTracker()
        self.kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))

    def process(self, frame) -> List[Detection]:
        cv2 = self.cv2
        mask = self.bg.apply(frame)
        _, mask = cv2.threshold(mask, 200, 255, cv2.THRESH_BINARY)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self.kernel)
        mask = cv2.dilate(mask, self.kernel, iterations=2)
        h, w = mask.shape[:2]
        min_area = self.cfg.motion_min_area_frac * w * h
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        dets = []
        for c in cnts:
            if cv2.contourArea(c) >= min_area:
                x, y, bw, bh = cv2.boundingRect(c)
                dets.append(Detection((float(x), float(y), float(x + bw), float(y + bh)), 0.5, "auto", "motion-blob"))
        return self.tracker.update(dets)

    def reset(self) -> None:
        self.tracker.reset()


def build_detector(cfg: PipelineConfig) -> BaseDetector:
    if cfg.detector_backend == "yolo-bytetrack":
        return YoloByteTrackDetector(cfg)
    if cfg.detector_backend == "yolo-iou":
        return YoloIoUDetector(cfg)
    if cfg.detector_backend == "motion":
        return MotionDetector(cfg)
    raise ModelUnavailable(f"Unknown detector backend '{cfg.detector_backend}'.")
