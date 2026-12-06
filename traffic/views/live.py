import json
import time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..models import Camera
from ..pipeline.capture import list_webcams
from ..services import live_service
from ..services.live_service import LiveStartError
from .common import safe_redirect


@login_required
def live_surveillance(request):
    cams = list(Camera.objects.filter(enabled=True))
    for c in cams:
        c.live = live_service.get_worker(c.pk) is not None
    return render(request, "traffic/live.html", {"cameras": cams})


@login_required
def webcam_monitor(request):
    cams = list(Camera.objects.filter(source_type="webcam"))
    for c in cams:
        c.live = live_service.get_worker(c.pk) is not None
    return render(request, "traffic/webcam.html", {"webcams": cams, "default_index": 0})


@login_required
@require_POST
def webcam_start(request):
    """Start (creating on first use) the camera record for a local webcam index."""
    try:
        index = int(request.POST.get("index", 0))
    except ValueError:
        index = 0
    cam, _ = Camera.objects.get_or_create(name=f"Local webcam {index}", defaults={
        "source_type": "webcam", "webcam_index": index, "location": "This computer", "created_by": request.user})
    if cam.source_type != "webcam":
        cam.source_type = "webcam"
    cam.webcam_index = index
    cam.save()
    try:
        live_service.start_camera(cam)
        return JsonResponse({"ok": True, "camera_id": cam.pk})
    except LiveStartError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)


@login_required
def api_webcams(request):
    try:
        return JsonResponse({"cameras": list_webcams(5)})
    except Exception as exc:
        return JsonResponse({"cameras": [], "error": str(exc)})


@login_required
@require_POST
def camera_start(request, pk):
    cam = get_object_or_404(Camera, pk=pk)
    try:
        live_service.start_camera(cam)
        msg = f"Started processing '{cam.name}'."
        ok = True
    except LiveStartError as exc:
        msg, ok = str(exc), False
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": ok, "message": msg}, status=200 if ok else 400)
    (messages.success if ok else messages.error)(request, msg)
    return safe_redirect(request, "camera_detail", pk=pk)


@login_required
@require_POST
def camera_stop(request, pk):
    live_service.stop_camera(pk)
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True})
    messages.info(request, "Camera processing stopped.")
    return safe_redirect(request, "camera_detail", pk=pk)


@login_required
@require_POST
def camera_reconnect(request, pk):
    ok = live_service.reconnect_camera(pk)
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": ok})
    (messages.info if ok else messages.warning)(request, "Reconnect requested." if ok else "Camera is not running.")
    return redirect("camera_detail", pk=pk)


@login_required
def camera_stats(request, pk):
    cam = get_object_or_404(Camera, pk=pk)
    st = live_service.sync_status(cam)
    st["rules"] = live_service.get_worker(pk).pipeline.status()["rules"] if live_service.get_worker(pk) else []
    return JsonResponse(st)


@login_required
def live_status(request):
    out = {}
    for c in Camera.objects.all():
        st = live_service.sync_status(c)
        out[str(c.pk)] = {"name": c.name, **{k: st.get(k) for k in ("state", "connection", "fps", "latency_ms", "frames", "error",
                                                                 "cpu_percent", "rss_mb", "reconnects", "counts")}}
    return JsonResponse({"cameras": out, "running": sum(1 for v in out.values() if v["state"] == "running")})


@login_required
def mjpeg_stream(request, pk):
    worker = live_service.get_worker(pk)
    if not worker:
        raise Http404("Camera is not running.")

    def gen():
        last = 0
        idle = 0
        while worker.is_alive():
            frame, last_new = worker.get_jpeg(last, 1.0)
            if not frame:
                idle += 1
                if idle > 30:
                    break
                continue
            idle, last = 0, last_new
            yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n"

    resp = StreamingHttpResponse(gen(), content_type="multipart/x-mixed-replace; boundary=frame")
    resp["Cache-Control"] = "no-store"
    return resp
