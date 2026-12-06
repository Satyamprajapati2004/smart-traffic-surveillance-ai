"""DjangoSink: buffers pipeline events and writes them to the database in batched transactions."""
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from django.core.files.base import ContentFile
from django.db import DatabaseError, transaction

from .db import refresh_connections
from django.db.models import F
from django.utils import timezone

from ..models import (AnalyticsRecord, CountingEvent, Evidence, PlateRecord, SystemLog, TrackingSession,
                      VehicleDetection, VehicleTrack, Violation)
from ..pipeline.sinks import EventSink

log = logging.getLogger("traffic.persistence")
MAX_BUFFER = 5000


class DjangoSink(EventSink):
    def __init__(self, session_id: int, camera_id: Optional[int] = None, job_id: Optional[int] = None,
                 time_base: Optional[datetime] = None, flush_every: int = 60, flush_seconds: float = 3.0):
        self.session_id, self.camera_id, self.job_id, self.time_base = session_id, camera_id, job_id, time_base
        self.flush_every, self.flush_seconds = flush_every, flush_seconds
        self.track_pk: Dict[int, int] = {}
        self.plate_pk: Dict[Tuple[int, str], int] = {}
        self.opened, self.closed, self.dets, self.counts, self.plates, self.viols, self.logs = [], [], [], [], [], [], []
        self._last_flush = timezone.now()
        self.write_errors = 0

    # ------------------------------------------------------------- helpers
    def _when(self, ts: float) -> datetime:
        return self.time_base + timedelta(seconds=ts) if self.time_base else timezone.now()

    def _pending(self) -> int:
        return len(self.opened) + len(self.closed) + len(self.dets) + len(self.counts) + len(self.plates) + len(self.viols)

    def _maybe_flush(self) -> None:
        if self._pending() >= self.flush_every or (timezone.now() - self._last_flush).total_seconds() >= self.flush_seconds:
            self.flush()

    # ------------------------------------------------------------- hooks
    def on_track_open(self, t):
        self.opened.append((t.track_id, t.vehicle_type, self._when(t.first_ts), t.first_ts, t.max_conf))
        self._maybe_flush()

    def on_track_close(self, t):
        self.closed.append((t.track_id, t.vehicle_type, self._when(t.last_ts), t.last_ts, t.max_conf, t.frames_seen,
                            t.lane, t.plate_text, self._when(t.first_ts)))
        self._maybe_flush()

    def on_detection(self, s):
        self.dets.append((s, self._when(s.ts)))
        self._maybe_flush()

    def on_count(self, e):
        self.counts.append((e, self._when(e.ts)))
        self._maybe_flush()

    def on_plate(self, e):
        self.plates.append((e, self._when(e.ts)))
        self._maybe_flush()

    def on_violation(self, e):
        self.viols.append((e, self._when(e.ts)))
        self.flush()   # violations are persisted immediately so reviewers are notified quickly

    def on_log(self, level, message):
        self.logs.append((level, message[:2000], timezone.now()))
        if level in ("error", "warning"):
            log.log(30 if level == "warning" else 40, message)

    def close(self):
        self.flush()

    # ------------------------------------------------------------- persistence
    def flush(self) -> None:
        if not (self._pending() or self.logs):
            self._last_flush = timezone.now()
            return
        refresh_connections()
        snap = (dict(self.track_pk), dict(self.plate_pk))
        try:
            with transaction.atomic():
                self._write()
            self._last_flush = timezone.now()
        except DatabaseError as exc:
            self.track_pk, self.plate_pk = snap   # rows created in the rolled-back transaction no longer exist
            self.write_errors += 1
            log.error("Database write failed (%s); will retry. Buffered events: %d", exc, self._pending())
            for name in ("opened", "closed", "dets", "counts", "plates", "viols"):   # bound memory use
                buf = getattr(self, name)
                if len(buf) > MAX_BUFFER:
                    del buf[: len(buf) - MAX_BUFFER]

    def _write(self) -> None:
        cam, sess = self.camera_id, self.session_id
        opened, closed, dets, counts, plates, viols, logs = (self.opened, self.closed, self.dets, self.counts,
                                                             self.plates, self.viols, self.logs)
        for tid, vtype, when, secs, conf in opened:
            obj, _ = VehicleTrack.objects.get_or_create(session_id=sess, track_id=tid, defaults={
                "camera_id": cam, "vehicle_type": vtype, "first_seen": when, "last_seen": when,
                "first_seconds": secs, "last_seconds": secs, "max_confidence": conf})
            self.track_pk[tid] = obj.pk
        for tid, vtype, when, secs, conf, frames, lane, plate, first_when in closed:
            pk = self.track_pk.get(tid)
            if pk is None:
                obj, _ = VehicleTrack.objects.get_or_create(session_id=sess, track_id=tid, defaults={
                    "camera_id": cam, "first_seen": first_when, "last_seen": when})
                pk = self.track_pk[tid] = obj.pk
            VehicleTrack.objects.filter(pk=pk).update(vehicle_type=vtype, last_seen=when, last_seconds=secs,
                                                      max_confidence=conf, frames_seen=frames, lane=lane, plate_text=plate)
            bucket = first_when.replace(minute=0, second=0, microsecond=0)
            scope = f"camera:{cam}" if cam else f"job:{self.job_id}"
            rec, created = AnalyticsRecord.objects.get_or_create(
                scope_key=scope, bucket=bucket, vehicle_type=vtype,
                defaults={"camera_id": cam, "job_id": self.job_id, "count": 1})
            if not created:
                AnalyticsRecord.objects.filter(pk=rec.pk).update(count=F("count") + 1)
        if dets:
            VehicleDetection.objects.bulk_create([VehicleDetection(
                job_id=self.job_id, session_id=sess, camera_id=cam, track_id=str(s.track_id), vehicle_type=s.vehicle_type,
                confidence=s.conf, frame_number=s.frame_no, timestamp_seconds=s.ts, lane=s.lane,
                x1=s.box[0], y1=s.box[1], x2=s.box[2], y2=s.box[3], created_at=when) for s, when in dets])
        if counts:
            CountingEvent.objects.bulk_create([CountingEvent(
                session_id=sess, camera_id=cam, track_id=self.track_pk.get(e.track_id), track_number=e.track_id,
                line_name=e.line, direction=e.direction, lane=e.lane, vehicle_type=e.vehicle_type,
                occurred_at=when, video_seconds=e.ts) for e, when in counts])
        for e, when in plates:
            key = (e.track_id, e.text)
            pk = self.plate_pk.get(key)
            if pk:
                PlateRecord.objects.filter(pk=pk, confidence__lt=e.conf).update(confidence=e.conf)
                continue
            rec = PlateRecord(job_id=self.job_id, session_id=sess, camera_id=cam, track_id=e.track_id, plate_text=e.text,
                              raw_text=e.raw_text[:64], confidence=e.conf, is_valid_format=e.valid_format,
                              plate_format=e.plate_format, timestamp_seconds=e.ts, detected_at=when)
            if e.crop_jpg:
                rec.crop.save(f"plate_{sess}_{e.track_id}_{e.frame_no}.jpg", ContentFile(e.crop_jpg), save=False)
            rec.save()
            self.plate_pk[key] = rec.pk
            if rec.crop:
                Evidence.objects.create(kind="plate", image=rec.crop.name, camera_id=cam, plate=rec,
                                        caption=f"Plate {e.text} (track #{e.track_id})", created_at=when)
        for e, when in viols:
            v = Violation(job_id=self.job_id, session_id=sess, camera_id=cam, track_id=e.track_id,
                          vehicle_type=e.vehicle_type, violation_type=e.code, description=e.description,
                          confidence=e.confidence, plate_text=e.plate_text, timestamp_seconds=e.ts, detected_at=when,
                          extra=e.extra or {})
            if e.evidence_jpg:
                v.evidence.save(f"viol_{e.code}_{sess}_{e.track_id}_{e.frame_no}.jpg", ContentFile(e.evidence_jpg), save=False)
            v.save()
            if v.evidence:
                Evidence.objects.create(kind="violation", image=v.evidence.name, camera_id=cam, violation=v,
                                        caption=f"{v.get_violation_type_display()} - track #{e.track_id}", created_at=when)
        if logs:
            SystemLog.objects.bulk_create([SystemLog(level=l, source=f"session:{sess}", message=m, camera_id=cam, created_at=w)
                                           for l, m, w in logs])
        for buf in (opened, closed, dets, counts, plates, viols, logs):
            buf.clear()
