#!/usr/bin/env python
"""Environment & project verification for SmartTraffic AI.

    python verify_setup.py                 # core checks
    python verify_setup.py --webcam        # also probe local cameras
    python verify_setup.py --rtsp "rtsp://user:pass@192.168.1.20:554/stream1"   # also test a CCTV stream
    python verify_setup.py --tests         # also run the automated test suites
    python verify_setup.py --video clip.mp4  # also benchmark the pipeline on a video

Every line is PASS / WARN / FAIL. WARN = optional feature unavailable (the app still runs); FAIL = must fix.
Credentials in --rtsp are never printed.
"""
import argparse
import importlib
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smarttraffic.settings")

results = []


def rec(level, name, detail=""):
    results.append((level, name, detail))
    print(f"[{level:<4}] {name}" + (f" - {detail}" if detail else ""))


def check_import(mod, required=True, hint=""):
    try:
        m = importlib.import_module(mod)
        rec("PASS", f"import {mod}", getattr(m, "__version__", ""))
        return m
    except Exception as exc:
        rec("FAIL" if required else "WARN", f"import {mod}", f"{type(exc).__name__}: {str(exc)[:90]} {hint}")
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--webcam", action="store_true")
    ap.add_argument("--rtsp")
    ap.add_argument("--tests", action="store_true")
    ap.add_argument("--video")
    a = ap.parse_args()

    v = sys.version_info
    rec("PASS" if (3, 10) <= v[:2] < (3, 14) else "WARN", "Python version", platform.python_version() +
        ("" if (3, 10) <= v[:2] < (3, 14) else " (3.10-3.12 recommended)"))
    rec("PASS", "Platform", platform.platform())

    # ---- required packages
    for mod, hint in (("django", "pip install -r requirements.txt"), ("cv2", "pip install opencv-python"),
                      ("numpy", ""), ("PIL", "pip install Pillow"), ("reportlab", ""), ("cryptography", "")):
        check_import(mod, True, hint)
    check_import("psutil", False, "(CPU/memory metrics will be blank)")
    # ---- AI packages
    ul = check_import("ultralytics", False, "-> vehicle detection disabled (pip install ultralytics)")
    check_import("torch", False)
    check_import("easyocr", False, "-> ANPR OCR disabled (pip install easyocr)")
    check_import("celery", False, "-> use USE_CELERY=0 or pip install celery redis")
    check_import("redis", False)

    # ---- Django
    dj = None
    try:
        import django
        django.setup()
        from django.conf import settings
        from django.core.management import call_command
        dj = True
        rec("PASS", "Django settings load", f"DEBUG={settings.DEBUG}, DB={settings.DATABASES['default']['ENGINE'].split('.')[-1]}")
        if settings.SECRET_KEY.startswith("dev-only"):
            rec("WARN", "SECRET_KEY", "default development key - set DJANGO_SECRET_KEY in .env before real use")
        import io
        buf = io.StringIO()
        try:
            call_command("check", stdout=buf, stderr=buf)
            rec("PASS", "manage.py check", buf.getvalue().strip().splitlines()[-1] if buf.getvalue().strip() else "no issues")
        except Exception as exc:
            rec("FAIL", "manage.py check", str(exc)[:300])
        buf = io.StringIO()
        try:
            call_command("makemigrations", "--check", "--dry-run", stdout=buf, stderr=buf)
            rec("PASS", "migrations match models")
        except SystemExit:
            rec("FAIL", "migrations drift", "run: python manage.py makemigrations traffic   (then migrate)")
        except Exception as exc:
            rec("FAIL", "makemigrations --check", str(exc)[:200])
        for d in (settings.MEDIA_ROOT, settings.LOGS_DIR):
            try:
                Path(d).mkdir(parents=True, exist_ok=True)
                t = Path(d) / ".w"
                t.write_text("x")
                t.unlink()
                rec("PASS", f"writable {Path(d).name}/")
            except Exception as exc:
                rec("FAIL", f"writable {d}", str(exc))
        from traffic.services.config_builder import model_status
        for r in model_status():
            rec("PASS" if r["ok"] else "WARN", r["name"], f"{r['path']} - {r['required_for']}" + ("" if r["ok"] else f" [{r['note']}]"))
        if settings.USE_CELERY:
            try:
                import redis
                redis.Redis.from_url(settings.CELERY_BROKER_URL, socket_connect_timeout=2).ping()
                rec("PASS", "Redis broker reachable")
            except Exception as exc:
                rec("FAIL", "Redis broker", f"{type(exc).__name__} - start Redis/Memurai or set USE_CELERY=0")
        else:
            rec("PASS", "Background jobs", "thread mode (USE_CELERY=0)")
    except Exception as exc:
        rec("FAIL", "Django setup", f"{type(exc).__name__}: {exc}")

    # ---- OpenCV video round trip (no Django needed)
    try:
        from tests_core.helpers import make_traffic_video
        from traffic.pipeline.runner import probe_video
        p = make_traffic_video(os.path.join(tempfile.mkdtemp(), "v.mp4"), frames=150)
        info = probe_video(p)
        rec("PASS", "OpenCV can write+read MP4", f"{info['width']}x{info['height']}, {info["frames"]} frames")
    except Exception as exc:
        rec("FAIL", "OpenCV video I/O", str(exc)[:200])
    try:
        from traffic.pipeline.config import PipelineConfig
        from traffic.pipeline.pipeline import TrafficPipeline
        from traffic.pipeline.runner import run_video
        from traffic.pipeline.sinks import MemorySink
        sink = MemorySink()
        pipe = TrafficPipeline(PipelineConfig.from_dict({"detector_backend": "motion", "counting_lines": [{"name": "m", "points": [[0, .5], [1, .5]]}]}), sink=sink)
        s = run_video(p, pipe)
        rec("PASS" if pipe.snapshot()["total_in"] + pipe.snapshot()["total_out"] >= 1 else "FAIL", "pipeline plumbing (motion diagnostic detector)",
            f"{s['avg_fps']:.0f} FPS, crossings={pipe.snapshot()['total_in'] + pipe.snapshot()['total_out']}")
    except Exception as exc:
        rec("FAIL", "pipeline plumbing", str(exc)[:200])

    # ---- real YOLO (only if installed and weights present)
    if ul is not None and dj:
        try:
            from traffic.pipeline.config import PipelineConfig
            from traffic.pipeline.detector import build_detector
            from django.conf import settings
            det = build_detector(PipelineConfig.from_dict({"model_path": settings.TRAFFIC_MODEL_PATH}))
            import numpy as np
            det.process(np.zeros((360, 640, 3), np.uint8))
            rec("PASS", "YOLO + ByteTrack load & inference", det.name)
        except Exception as exc:
            rec("WARN", "YOLO + ByteTrack", f"{str(exc)[:160]}")

    if a.webcam:
        from traffic.pipeline.capture import list_webcams
        cams = list_webcams(5)
        rec("PASS" if cams else "WARN", "webcam probe", ", ".join(f"#{c['index']} {c['width']}x{c['height']}" for c in cams) or "no working camera found")
    if a.rtsp:
        from traffic.pipeline.capture import mask_url, split_credentials, test_connection
        _b, u, pw = split_credentials(a.rtsp)
        r = test_connection(a.rtsp, "rtsp", secrets=(u, pw))
        rec("PASS" if r["ok"] else "FAIL", f"RTSP {mask_url(a.rtsp)}", f"{r['message']} ({r['width']}x{r['height']}, {r['elapsed_ms']} ms)")
    if a.video:
        from traffic.pipeline.benchmark import benchmark
        try:
            r = benchmark(a.video, {"detector_backend": "yolo-bytetrack" if ul else "motion"})
            rec("PASS", f"benchmark {r['detector']}", f"{r['avg_fps']} FPS, p95 {r['latency_ms']['p95_ms']} ms, cpu {r['avg_cpu_percent']}, rss {r['peak_rss_mb']} MB")
        except Exception as exc:
            rec("FAIL", "benchmark", str(exc)[:200])
    if a.tests:
        for label, cmd in (("core tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests_core", "-t", "."]),
                           ("django tests", [sys.executable, "manage.py", "test", "traffic"])):
            r = subprocess.run(cmd, capture_output=True, text=True)
            tail = (r.stderr or r.stdout).strip().splitlines()[-3:]
            rec("PASS" if r.returncode == 0 else "FAIL", label, " | ".join(tail))

    fails = sum(1 for r in results if r[0] == "FAIL")
    warns = sum(1 for r in results if r[0] == "WARN")
    print(f"\nSummary: {sum(1 for r in results if r[0] == 'PASS')} passed, {warns} warnings, {fails} failed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
