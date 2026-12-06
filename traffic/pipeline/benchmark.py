"""Performance benchmark of the pipeline on a video file (FPS, latency, CPU, memory). No Django needed."""
from __future__ import annotations

import json
import os
import tempfile
from typing import Any, Dict

from .config import PipelineConfig
from .pipeline import TrafficPipeline
from .runner import run_video
from .sinks import MemorySink


def benchmark(video: str, cfg_dict: Dict[str, Any], max_frames: int = 300, stride: int = 1) -> Dict[str, Any]:
    cfg = PipelineConfig.from_dict(cfg_dict)
    sink = MemorySink()
    pipe = TrafficPipeline(cfg, sink=sink, camera_name="benchmark")
    out = os.path.join(tempfile.mkdtemp(prefix="stai_bench_"), "bench.mp4")
    s = run_video(video, pipe, out, frame_stride=stride, max_frames=max_frames)
    snap = pipe.snapshot()
    return {"video": os.path.basename(video), "detector": pipe.detector.name, "resolution": f"{s['width']}x{s['height']}",
            "frames_processed": s["frames_processed"], "avg_fps": round(s["avg_fps"], 2),
            "latency_ms": {k: round(v, 1) for k, v in s["latency"].items()}, "avg_cpu_percent": s["avg_cpu_percent"],
            "peak_rss_mb": round(s["peak_rss_mb"], 1) if s["peak_rss_mb"] else None, "unique_tracks": snap["unique"],
            "crossings": snap["total_in"] + snap["total_out"], "plates": snap["plates"], "violations": snap["violations"],
            "config": {"detector_backend": cfg.detector_backend, "model": cfg.model_path, "imgsz": cfg.imgsz,
                       "max_frame_width": cfg.max_frame_width, "device": cfg.device or "auto"}}


def main(argv=None):  # python -m traffic.pipeline.benchmark video.mp4 [--backend motion]
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video")
    ap.add_argument("--backend", default="yolo-bytetrack", choices=["yolo-bytetrack", "yolo-iou", "motion"])
    ap.add_argument("--model", default="yolov8n.pt")
    ap.add_argument("--frames", type=int, default=300)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--width", type=int, default=960)
    a = ap.parse_args(argv)
    print(json.dumps(benchmark(a.video, {"detector_backend": a.backend, "model_path": a.model, "max_frame_width": a.width},
                               a.frames, a.stride), indent=2))


if __name__ == "__main__":
    main()
