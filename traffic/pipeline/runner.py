"""Offline video runner: file -> pipeline -> annotated video, with progress, cancel and stride."""
from __future__ import annotations

import shutil
import subprocess
import time
from typing import Any, Callable, Dict, Optional

from .metrics import LatencyStats, ResourceSampler
from .pipeline import TrafficPipeline


class VideoOpenError(RuntimeError):
    pass


def probe_video(path: str) -> Dict[str, Any]:
    import cv2
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise VideoOpenError("Could not open the video. Use a valid MP4 (H.264), AVI, MOV or MKV file.")
    info = {"fps": cap.get(cv2.CAP_PROP_FPS) or 0.0, "frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0),
            "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0), "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)}
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        raise VideoOpenError("The video opened but no frames could be decoded (corrupt or unsupported codec).")
    return info


def _open_writer(path: str, fps: float, size):
    import cv2
    for codec in ("avc1", "mp4v"):
        wr = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*codec), fps, size)
        if wr.isOpened():
            return wr, codec
        wr.release()
    return None, ""


def transcode_h264(src: str, dst: str) -> bool:
    """Optional: re-encode to browser-playable H.264 if ffmpeg is on PATH."""
    ff = shutil.which("ffmpeg")
    if not ff:
        return False
    try:
        r = subprocess.run([ff, "-y", "-loglevel", "error", "-i", src, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", dst], capture_output=True, timeout=1800)
        return r.returncode == 0
    except Exception:
        return False


def run_video(path: str, pipeline: TrafficPipeline, output_path: Optional[str] = None,
              progress: Optional[Callable[[int, int, float], None]] = None,
              should_stop: Optional[Callable[[], bool]] = None, frame_stride: int = 1,
              progress_every: int = 20, max_frames: int = 0) -> Dict[str, Any]:
    import cv2
    info = probe_video(path)
    cap = cv2.VideoCapture(path)
    fps_in = info["fps"] or 25.0
    stride = max(1, int(frame_stride))
    writer, codec, writer_error = None, "", ""
    lat, res = LatencyStats(), ResourceSampler()
    peak_rss, cpu_samples = 0.0, []
    read = processed = 0
    interrupted = False
    started = time.perf_counter()
    try:
        while True:
            ok = cap.grab()
            if not ok:
                break
            read += 1
            if (read - 1) % stride:
                continue
            ok, frame = cap.retrieve()
            if not ok or frame is None:
                continue
            if should_stop and should_stop():
                interrupted = True
                break
            ts = (read - 1) / fps_in
            pipeline.fps = processed / max(time.perf_counter() - started, 1e-6)
            result = pipeline.process_frame(frame, read, ts)
            lat.add(result.latency_ms)
            processed += 1
            if output_path and writer is None and not writer_error:
                h, w = result.frame.shape[:2]
                writer, codec = _open_writer(output_path, max(1.0, fps_in / stride), (w, h))
                if writer is None:
                    writer_error = "No usable video codec for writing the annotated video."
            if writer is not None:
                writer.write(result.frame)
            if processed % progress_every == 0:
                s = res.sample()
                if s["rss_mb"]:
                    peak_rss = max(peak_rss, s["rss_mb"])
                if s["cpu_percent"] is not None:
                    cpu_samples.append(s["cpu_percent"])
                if progress:
                    progress(read, info["frames"], processed / max(time.perf_counter() - started, 1e-6))
            if max_frames and processed >= max_frames:
                break
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        pipeline.finish()
    wall = time.perf_counter() - started
    s = lat.summary()
    return {"frames_read": read, "frames_processed": processed, "total_frames": info["frames"], "video_fps": fps_in,
            "wall_seconds": wall, "avg_fps": processed / wall if wall > 0 else 0.0, "latency": s,
            "interrupted": interrupted, "codec": codec, "writer_error": writer_error,
            "peak_rss_mb": peak_rss or None, "avg_cpu_percent": (sum(cpu_samples) / len(cpu_samples)) if cpu_samples else None,
            "width": info["width"], "height": info["height"]}
