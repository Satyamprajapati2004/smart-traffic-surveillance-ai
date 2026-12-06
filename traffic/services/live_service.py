"""Starts/stops live camera workers (webcam + RTSP) and keeps Camera.status in sync."""
import logging
from typing import Optional

from django.conf import settings
from .db import refresh_connections
from django.utils import timezone

from ..models import Camera, SystemLog, TrackingSession
from ..pipeline.capture import make_rtsp, make_webcam
from ..pipeline.config import PipelineConfig, validate_config
from ..pipeline.live import CapacityError, LiveManager, LiveWorker
from ..pipeline.models import ModelUnavailable
from ..pipeline.pipeline import TrafficPipeline
from .config_builder import build_config
from .persistence import DjangoSink
from .settings_store import get_setting

log = logging.getLogger("traffic.live")
manager = LiveManager(max_workers=settings.MAX_LIVE_CAMERAS)


class LiveStartError(RuntimeError):
    """User-facing reason a camera could not be started."""


def _key(camera_id) -> str:
    return str(camera_id)


def _on_stop(worker: LiveWorker) -> None:
    refresh_connections()
    try:
        cid = int(worker.key)
        sid = getattr(worker, "session_id", None)
        if sid:
            TrackingSession.objects.filter(pk=sid).update(
                status="failed" if worker.state == "error" else "completed", ended_at=timezone.now(),
                frames_processed=worker.frames, avg_fps=worker.fps.fps)
        Camera.objects.filter(pk=cid).update(status="error" if worker.state == "error" else "offline",
                                             last_error=(worker.error or "")[:1000])
        if worker.state == "error":
            SystemLog.objects.create(level="error", source=f"camera:{cid}", camera_id=cid, message=worker.error[:2000])
    finally:
        refresh_connections()


def start_camera(camera: Camera) -> LiveWorker:
    if not camera.enabled:
        raise LiveStartError("This camera is disabled.")
    cfg_dict = build_config(camera)
    problems = validate_config(cfg_dict)
    if problems:
        raise LiveStartError("Invalid camera configuration: " + " | ".join(problems))
    cfg = PipelineConfig.from_dict(cfg_dict)
    if camera.source_type == "rtsp":
        if not camera.stream_url:
            raise LiveStartError("No RTSP URL configured for this camera.")
        source = make_rtsp(camera.build_stream_url(), camera.name, max_retries=int((camera.config or {}).get("max_retries", 0)),
                           secrets=camera.secrets())
    else:
        source = make_webcam(camera.webcam_index, name=camera.name)
    manager.max_workers = int(get_setting("max_live_cameras"))
    session = TrackingSession.objects.create(mode=camera.source_type, camera=camera, detector_backend=cfg.detector_backend)
    sink = DjangoSink(session.pk, camera.pk)
    try:
        pipe = TrafficPipeline(cfg, sink=sink, camera_name=camera.name)
    except ModelUnavailable as exc:
        session.status = "failed"
        session.ended_at = timezone.now()
        session.save()
        Camera.objects.filter(pk=camera.pk).update(status="error", last_error=str(exc)[:1000])
        raise LiveStartError(f"AI model unavailable: {exc}") from exc
    worker = LiveWorker(_key(camera.pk), camera.name, source, pipe, target_fps=float(get_setting("live_target_fps")),
                        frame_stride=cfg.frame_stride, on_stop=_on_stop)
    worker.session_id = session.pk
    try:
        manager.start(_key(camera.pk), worker)
    except CapacityError as exc:
        session.delete()
        raise LiveStartError(str(exc)) from exc
    Camera.objects.filter(pk=camera.pk).update(status="connecting", last_error="")
    SystemLog.objects.create(level="info", source=f"camera:{camera.pk}", camera=camera,
                             message=f"Live processing started ({camera.get_source_type_display()}, {camera.masked_url or 'index ' + str(camera.webcam_index)}).")
    return worker


def stop_camera(camera_id: int) -> bool:
    ok = manager.stop(_key(camera_id))
    Camera.objects.filter(pk=camera_id).update(status="offline")
    return ok


def reconnect_camera(camera_id: int) -> bool:
    w = manager.get(_key(camera_id))
    if not w or not w.is_alive():
        return False
    w.source.reconnect()
    return True


def get_worker(camera_id: int) -> Optional[LiveWorker]:
    w = manager.get(_key(camera_id))
    return w if w and w.is_alive() else None


def sync_status(camera: Camera) -> dict:
    """Refresh Camera.status from the running worker; returns the stats dict (or an offline stub)."""
    w = get_worker(camera.pk)
    if not w:
        return {"state": "stopped", "connection": "idle", "fps": 0, "counts": {}}
    st = w.stats()
    mapped = {"connected": "online", "connecting": "connecting", "reconnecting": "reconnecting", "failed": "error"}.get(
        st["connection"], "connecting")
    updates = {"status": mapped}
    if mapped == "online":
        updates["last_seen"] = timezone.now()
        updates["last_error"] = ""
    elif st["error"]:
        updates["last_error"] = st["error"][:1000]
    Camera.objects.filter(pk=camera.pk).update(**updates)
    return st
