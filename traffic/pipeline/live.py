"""Live processing workers (webcam / RTSP) with an MJPEG-ready latest-frame buffer."""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, Optional, Tuple

from .metrics import FpsMeter, LatencyStats, ResourceSampler
from .pipeline import TrafficPipeline

log = logging.getLogger("traffic.live")


class CapacityError(RuntimeError):
    pass


class LiveWorker(threading.Thread):
    def __init__(self, key: str, name: str, source, pipeline: TrafficPipeline, target_fps: float = 12.0,
                 jpeg_quality: int = 70, frame_stride: int = 1, on_stop: Optional[Callable[["LiveWorker"], None]] = None):
        super().__init__(name=f"live-{key}", daemon=True)
        self.key, self.cam_name, self.source, self.pipeline = key, name, source, pipeline
        self.target_fps, self.jpeg_quality, self.frame_stride, self.on_stop = target_fps, jpeg_quality, max(1, frame_stride), on_stop
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.latest_jpeg: bytes = b""
        self.jpeg_id = 0
        self.fps = FpsMeter()
        self.latency = LatencyStats()
        self.resources = ResourceSampler()
        self.frames = 0
        self.started_at = datetime.now()
        self.error = ""
        self.state = "starting"       # starting | running | stopped | error

    # ---------------------------------------------------------------- loop
    def run(self) -> None:
        import cv2
        self.source.start()
        last_id, n, t_start, min_dt = 0, 0, time.perf_counter(), 1.0 / max(self.target_fps, 1.0)
        last_proc = 0.0
        try:
            while not self.stop_event.is_set():
                if self.source.status == "failed":
                    self.state, self.error = "error", self.source.last_error or "Camera connection failed."
                    break
                ok, frame, fid = self.source.read(last_id, timeout=0.5)
                if not ok:
                    continue
                last_id = fid
                n += 1
                if n % self.frame_stride:
                    continue
                now = time.perf_counter()
                if now - last_proc < min_dt:
                    continue
                last_proc = now
                self.state = "running"
                self.pipeline.fps = self.fps.fps
                res = self.pipeline.process_frame(frame.copy(), n, now - t_start)
                self.fps.tick()
                self.latency.add(res.latency_ms)
                self.frames += 1
                ok, buf = cv2.imencode(".jpg", res.frame, [int(cv2.IMWRITE_JPEG_QUALITY), self.jpeg_quality])
                if ok:
                    with self.lock:
                        self.latest_jpeg, self.jpeg_id = buf.tobytes(), self.jpeg_id + 1
                if self.frames % 60 == 0:
                    self.pipeline.sink.flush()
        except Exception as exc:  # keep the app alive; surface the error in the UI
            log.exception("Live worker %s crashed", self.key)
            self.state, self.error = "error", f"{type(exc).__name__}: {exc}"
        finally:
            try:
                self.source.stop()
                self.pipeline.finish()
            except Exception:
                log.exception("Error while closing worker %s", self.key)
            if self.state != "error":
                self.state = "stopped"
            if self.on_stop:
                try:
                    self.on_stop(self)
                except Exception:
                    log.exception("on_stop callback failed")

    def stop(self) -> None:
        self.stop_event.set()

    def get_jpeg(self, last_id: int = 0, timeout: float = 1.0) -> Tuple[bytes, int]:
        end = time.time() + timeout
        while time.time() < end:
            with self.lock:
                if self.jpeg_id != last_id and self.latest_jpeg:
                    return self.latest_jpeg, self.jpeg_id
            time.sleep(0.02)
        return b"", last_id

    def stats(self) -> Dict[str, Any]:
        lat, res = self.latency.summary(), self.resources.sample()
        return {"key": self.key, "name": self.cam_name, "state": self.state, "connection": self.source.status,
                "error": self.error or self.source.last_error, "fps": round(self.fps.fps, 1), "frames": self.frames,
                "latency_ms": round(lat["mean_ms"], 1), "p95_ms": round(lat["p95_ms"], 1),
                "cpu_percent": res["cpu_percent"], "rss_mb": round(res["rss_mb"], 1) if res["rss_mb"] else None,
                "reconnects": getattr(self.source, "reconnects", 0), "attempts": getattr(self.source, "attempts", 0),
                "started_at": self.started_at.isoformat(timespec="seconds"), "counts": self.pipeline.snapshot()}


class LiveManager:
    """Owns running workers; enforces a limit on simultaneous cameras."""

    def __init__(self, max_workers: int = 2):
        self.max_workers = max_workers
        self.workers: Dict[str, LiveWorker] = {}
        self._lock = threading.Lock()

    def running(self) -> int:
        return sum(1 for w in self.workers.values() if w.is_alive())

    def start(self, key: str, worker: LiveWorker) -> LiveWorker:
        with self._lock:
            old = self.workers.get(key)
            if old and old.is_alive():
                raise CapacityError("This camera is already running.")
            if self.running() >= self.max_workers:
                raise CapacityError(f"Maximum simultaneous cameras reached ({self.max_workers}). Stop one first or "
                                    f"raise 'max_live_cameras' in System Settings.")
            self.workers[key] = worker
            worker.start()
            return worker

    def get(self, key: str) -> Optional[LiveWorker]:
        return self.workers.get(key)

    def stop(self, key: str, wait: float = 10.0) -> bool:
        w = self.workers.get(key)
        if not w:
            return False
        w.stop()
        w.join(timeout=wait)
        return True

    def stop_all(self) -> None:
        for k in list(self.workers):
            self.stop(k)

    def all_stats(self) -> Dict[str, Dict[str, Any]]:
        return {k: w.stats() for k, w in self.workers.items()}
