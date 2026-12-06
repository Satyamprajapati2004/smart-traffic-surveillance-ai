from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..forms import CameraForm
from ..models import Camera, PlateRecord, SystemLog, VehicleTrack, Violation
from ..permissions import admin_required
from ..pipeline.capture import test_connection
from ..services import analytics, live_service
from .common import paginate


@login_required
def camera_list(request):
    cams = list(Camera.objects.all())
    for c in cams:
        c.live = live_service.get_worker(c.pk) is not None
    return render(request, "traffic/cameras.html", {"cameras": cams})


@admin_required
def camera_add(request):
    form = CameraForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cam = form.save(request.user)
        SystemLog.objects.create(level="info", source="cameras", camera=cam, message=f"Camera '{cam.name}' created by {request.user}.")
        messages.success(request, "Camera saved. Credentials are stored encrypted.")
        return redirect("camera_detail", pk=cam.pk)
    return render(request, "traffic/camera_form.html", {"form": form, "title": "Add camera"})


@admin_required
def camera_edit(request, pk):
    cam = get_object_or_404(Camera, pk=pk)
    form = CameraForm(request.POST or None, instance=cam)
    if request.method == "POST" and form.is_valid():
        form.save(request.user)
        if live_service.get_worker(cam.pk):
            messages.warning(request, "Saved. Restart the camera for configuration changes to take effect.")
        else:
            messages.success(request, "Camera updated.")
        return redirect("camera_detail", pk=cam.pk)
    return render(request, "traffic/camera_form.html", {"form": form, "title": f"Edit {cam.name}", "camera": cam})


@admin_required
@require_POST
def camera_delete(request, pk):
    cam = get_object_or_404(Camera, pk=pk)
    live_service.stop_camera(pk)
    cam.delete()
    messages.success(request, "Camera deleted (its historical records are kept without a camera link).")
    return redirect("camera_list")


@login_required
def camera_detail(request, pk):
    cam = get_object_or_404(Camera, pk=pk)
    live_service.sync_status(cam)
    cam.refresh_from_db()
    ctx = {"camera": cam, "live": live_service.get_worker(pk) is not None, "totals": analytics.totals(pk),
           "violations": Violation.objects.filter(camera=cam)[:8], "plates": PlateRecord.objects.filter(camera=cam)[:8],
           "logs": SystemLog.objects.filter(camera=cam)[:10]}
    return render(request, "traffic/camera_detail.html", ctx)


@admin_required
@require_POST
def camera_test(request, pk):
    cam = get_object_or_404(Camera, pk=pk)
    if live_service.get_worker(pk):
        return JsonResponse({"ok": True, "message": "Camera is currently streaming.", "width": 0, "height": 0})
    target = cam.build_stream_url() if cam.source_type == "rtsp" else cam.webcam_index
    res = test_connection(target, cam.source_type, secrets=cam.secrets())
    SystemLog.objects.create(level="info" if res["ok"] else "warning", source="cameras", camera=cam,
                             message=f"Connection test: {res['message']}")
    return JsonResponse(res)
