"""Video-job processing: runs the pipeline on an uploaded video and persists results."""
import logging
import os
import threading
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from .db import refresh_connections
from django.utils import timezone

from ..models import SystemLog, TrackingSession, VideoJob
from ..pipeline.config import PipelineConfig, validate_config
from ..pipeline.models import ModelUnavailable
from ..pipeline.pipeline import TrafficPipeline
from ..pipeline.runner import VideoOpenError, run_video, transcode_h264
from .config_builder import build_config
from .persistence import DjangoSink

log = logging.getLogger("traffic.jobs")


def _fail(job, session, message, status="failed"):
    job.status, job.error_message, job.processed_at = status, message[:2000], timezone.now()
    job.save(update_fields=["status", "error_message", "processed_at"])
    if session:
        session.status, session.ended_at = "failed" if status == "failed" else "interrupted", timezone.now()
        session.save(update_fields=["status", "ended_at"])
    SystemLog.objects.create(level="error", source=f"job:{job.pk}", message=message[:2000], camera=job.camera)


def process_job(job_id: int, task_id: str = "") -> None:
    refresh_connections()
    job = VideoJob.objects.select_related("camera").get(pk=job_id)
    if job.cancel_requested:
        _fail(job, None, "Cancelled before processing started.", "cancelled")
        return
    job.status, job.started_at, job.error_message, job.progress = "processing", timezone.now(), "", 0
    if task_id:
        job.celery_task_id = task_id
    job.save(update_fields=["status", "started_at", "error_message", "progress", "celery_task_id"])
    session = TrackingSession.objects.create(mode="video", camera=job.camera, job=job)
    cfg_dict = build_config(job.camera, job.config)
    problems = validate_config(cfg_dict)
    if problems:
        return _fail(job, session, "Invalid configuration: " + " | ".join(problems))
    cfg = PipelineConfig.from_dict(cfg_dict)
    session.detector_backend = cfg.detector_backend
    session.save(update_fields=["detector_backend"])
    base_time = job.recording_started_at or job.started_at
    sink = DjangoSink(session.pk, job.camera_id, job.pk, time_base=base_time)
    try:
        pipe = TrafficPipeline(cfg, sink=sink, camera_name=job.camera.name if job.camera else job.title, time_base=base_time)
    except ModelUnavailable as exc:
        return _fail(job, session, f"AI model unavailable: {exc}")
    except Exception as exc:
        log.exception("Pipeline construction failed")
        return _fail(job, session, f"Could not start the AI pipeline: {exc}")

    rel = Path("annotated") / timezone.now().strftime("%Y/%m") / f"job_{job.pk}.mp4"
    out_abs = Path(settings.MEDIA_ROOT) / rel
    out_abs.parent.mkdir(parents=True, exist_ok=True)
    state = {"n": 0}

    def progress(read, total, fps):
        pct = int(min(99, read * 100 / total)) if total else 0
        VideoJob.objects.filter(pk=job.pk).update(progress=pct, processed_frames=read, total_frames=total, avg_fps=fps)

    def should_stop():
        state["n"] += 1
        if state["n"] % 10:
            return False
        return VideoJob.objects.filter(pk=job.pk, cancel_requested=True).exists()

    try:
        summary = run_video(job.video.path, pipe, str(out_abs), progress=progress, should_stop=should_stop,
                            frame_stride=cfg.frame_stride)
    except VideoOpenError as exc:
        return _fail(job, session, str(exc))
    except Exception as exc:
        log.exception("Video processing failed")
        try:
            sink.flush()
        except Exception:
            pass
        return _fail(job, session, f"Processing error: {type(exc).__name__}: {exc}")

    final = out_abs
    if summary["frames_processed"] and out_abs.exists() and summary["codec"] != "avc1":
        h264 = out_abs.with_name(out_abs.stem + "_h264.mp4")
        if transcode_h264(str(out_abs), str(h264)):
            os.replace(h264, out_abs)   # browser-playable copy replaces the OpenCV mp4v file
            summary["transcoded_h264"] = True
    job.refresh_from_db()
    job.annotated_video = str(rel).replace("\\", "/") if out_abs.exists() and not summary["writer_error"] else ""
    job.processed_frames, job.total_frames, job.avg_fps = summary["frames_read"], summary["total_frames"], summary["avg_fps"]
    job.progress = 100 if not summary["interrupted"] else job.progress
    job.status = "cancelled" if summary["interrupted"] else "completed"
    job.processed_at = timezone.now()
    st = pipe.status()
    job.summary = {"counts": pipe.snapshot(), "latency_ms": summary["latency"], "wall_seconds": round(summary["wall_seconds"], 2),
                   "peak_rss_mb": summary["peak_rss_mb"], "avg_cpu_percent": summary["avg_cpu_percent"],
                   "codec": summary["codec"], "writer_error": summary["writer_error"], "rules": st["rules"],
                   "anpr": st["anpr"], "detector": st["detector"], "frame_stride": cfg.frame_stride,
                   "transcoded_h264": summary.get("transcoded_h264", False)}
    if summary["interrupted"]:
        job.error_message = "Processing was cancelled; partial results up to the cancellation point were saved."
    job.save()
    session.status = "interrupted" if summary["interrupted"] else "completed"
    session.ended_at, session.frames_processed, session.avg_fps = timezone.now(), summary["frames_processed"], summary["avg_fps"]
    session.save()


def _thread_target(job_id):
    try:
        process_job(job_id)
    except Exception:
        log.exception("Unhandled error in job thread")
        VideoJob.objects.filter(pk=job_id, status__in=("queued", "processing")).update(
            status="failed", error_message="Unexpected internal error; see logs/smarttraffic.log.")
    finally:
        refresh_connections()


def enqueue_job(job: VideoJob) -> str:
    """Queue a job via Celery (USE_CELERY=1) or a background thread. Returns the mode used."""
    job.status, job.cancel_requested, job.error_message = "queued", False, ""
    job.save(update_fields=["status", "cancel_requested", "error_message"])
    if settings.USE_CELERY:
        try:
            from ..tasks import process_video_job
            process_video_job.apply_async(args=[job.pk], retry=False)
            return "celery"
        except Exception as exc:
            msg = f"Background queue unavailable ({type(exc).__name__}). Is Redis running and the Celery worker started?"
            VideoJob.objects.filter(pk=job.pk).update(status="failed", error_message=msg)
            SystemLog.objects.create(level="error", source=f"job:{job.pk}", message=msg)
            return "failed"
    threading.Thread(target=_thread_target, args=(job.pk,), daemon=True, name=f"job-{job.pk}").start()
    return "thread"


def reap_stale_jobs(minutes: int = 3) -> int:
    """Thread mode cannot survive a server restart: mark orphaned 'processing/queued' jobs as interrupted."""
    if settings.USE_CELERY:
        return 0
    cutoff = timezone.now() - timedelta(minutes=minutes)
    alive = {t.name for t in threading.enumerate()}
    n = 0
    for job in VideoJob.objects.filter(status__in=("queued", "processing")):
        if f"job-{job.pk}" not in alive and (job.started_at or job.created_at) < cutoff:
            _fail(job, None, "Processing was interrupted (server restarted or thread stopped). Re-run the job.", "cancelled")
            n += 1
    return n
