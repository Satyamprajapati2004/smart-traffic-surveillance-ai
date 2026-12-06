"""Event sink interface: the pipeline reports events here; Django persists them (traffic.services.persistence)."""
from __future__ import annotations

from typing import List

from .types import CountEvent, DetectionSample, PlateEvent, TrackState, ViolationEvent


class EventSink:
    """No-op base. Override the hooks you need."""

    def on_track_open(self, track: TrackState) -> None: ...
    def on_track_close(self, track: TrackState) -> None: ...
    def on_detection(self, sample: DetectionSample) -> None: ...
    def on_count(self, event: CountEvent) -> None: ...
    def on_plate(self, event: PlateEvent) -> None: ...
    def on_violation(self, event: ViolationEvent) -> None: ...
    def on_log(self, level: str, message: str) -> None: ...
    def flush(self) -> None: ...
    def close(self) -> None: ...


class MemorySink(EventSink):
    """Collects everything in lists (used by tests, benchmarks and the CLI)."""

    def __init__(self):
        self.opened: List[TrackState] = []
        self.closed: List[TrackState] = []
        self.detections: List[DetectionSample] = []
        self.counts: List[CountEvent] = []
        self.plates: List[PlateEvent] = []
        self.violations: List[ViolationEvent] = []
        self.logs: List[tuple] = []

    def on_track_open(self, track): self.opened.append(track)
    def on_track_close(self, track): self.closed.append(track)
    def on_detection(self, sample): self.detections.append(sample)
    def on_count(self, event): self.counts.append(event)
    def on_plate(self, event): self.plates.append(event)
    def on_violation(self, event): self.violations.append(event)
    def on_log(self, level, message): self.logs.append((level, message))
