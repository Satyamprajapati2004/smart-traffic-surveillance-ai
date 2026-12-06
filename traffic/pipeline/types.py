"""Shared data types for the computer-vision pipeline (no Django imports)."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, List, Optional, Tuple

Box = Tuple[float, float, float, float]
Point = Tuple[float, float]

VEHICLE_TYPES = ("car", "motorcycle", "bus", "truck", "bicycle", "auto")

_ALIASES = {
    "car": "car", "sedan": "car", "suv": "car", "van": "car", "jeep": "car", "taxi": "car",
    "motorcycle": "motorcycle", "motorbike": "motorcycle", "bike": "motorcycle",
    "scooter": "motorcycle", "two wheeler": "motorcycle", "2 wheeler": "motorcycle",
    "bus": "bus", "minibus": "bus",
    "truck": "truck", "lorry": "truck", "pickup": "truck", "tempo": "truck",
    "bicycle": "bicycle", "cycle": "bicycle",
    "auto": "auto", "autorickshaw": "auto", "auto rickshaw": "auto", "rickshaw": "auto",
    "three wheeler": "auto", "3 wheeler": "auto", "tuk tuk": "auto", "e rickshaw": "auto",
}


def normalize_vehicle_type(name: str) -> Optional[str]:
    """Map a model class name to one of VEHICLE_TYPES, or None if it is not a vehicle."""
    n = (name or "").lower().strip().replace("_", " ").replace("-", " ")
    return _ALIASES.get(n)


@dataclass
class Detection:
    box: Box
    conf: float
    vehicle_type: str
    cls_name: str = ""
    track_id: Optional[int] = None


@dataclass
class TrackState:
    track_id: int
    vehicle_type: str
    box: Box
    conf: float
    first_frame: int
    first_ts: float
    last_frame: int
    last_ts: float
    point: Point = (0.0, 0.0)
    prev_point: Optional[Point] = None
    max_conf: float = 0.0
    frames_seen: int = 0
    lane: str = ""
    history: Deque[Tuple[int, float, Point]] = field(default_factory=lambda: deque(maxlen=150))
    type_votes: Dict[str, int] = field(default_factory=dict)
    plate_text: str = ""
    plate_conf: float = 0.0
    plate_valid: bool = False
    plate_candidates: Dict[str, Dict[str, float]] = field(default_factory=dict)
    ocr_attempts: int = 0
    last_ocr_frame: int = -10_000
    last_sample_ts: float = -1e9
    zone_frames: Dict[str, int] = field(default_factory=dict)

    def update(self, det: Detection, frame_no: int, ts: float, point: Point) -> None:
        self.prev_point = self.point if self.frames_seen else None
        self.point = point
        self.box = det.box
        self.conf = det.conf
        self.max_conf = max(self.max_conf, det.conf)
        self.last_frame = frame_no
        self.last_ts = ts
        self.frames_seen += 1
        self.history.append((frame_no, ts, point))
        self.type_votes[det.vehicle_type] = self.type_votes.get(det.vehicle_type, 0) + 1
        self.vehicle_type = max(self.type_votes.items(), key=lambda kv: kv[1])[0]


@dataclass
class DetectionSample:
    track_id: int
    vehicle_type: str
    conf: float
    box: Box
    frame_no: int
    ts: float
    lane: str = ""


@dataclass
class CountEvent:
    track_id: int
    vehicle_type: str
    line: str
    direction: str  # "in" or "out"
    lane: str
    frame_no: int
    ts: float


@dataclass
class PlateEvent:
    track_id: int
    text: str
    raw_text: str
    conf: float
    valid_format: bool
    plate_format: str
    crop_jpg: bytes
    frame_no: int
    ts: float


@dataclass
class ViolationEvent:
    code: str
    description: str
    track_id: int
    vehicle_type: str
    confidence: float
    plate_text: str
    evidence_jpg: bytes
    frame_no: int
    ts: float
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class FrameResult:
    frame: Any
    tracks: List[TrackState]
    counts: Dict[str, Any]
    latency_ms: float
    frame_no: int
