import json

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from ..models import Camera, SystemLog, TrackingSession, VideoJob, Violation
from ..services import analytics
from ..services.live_service import manager
from .common import date_range, to_int


@login_required
def dashboard(request):
    camera_id = to_int(request.GET.get("camera"))
    start, end = date_range(request)
    ctx = {
        "totals": analytics.totals(camera_id, start, end),
        "charts": {**analytics.charts(camera_id, start, end), "hourly_types": analytics.recent_hourly_by_type(24)},
        "recent_violations": Violation.objects.select_related("camera")[:6],
        "recent_jobs": VideoJob.objects.all()[:5],
        "cameras": Camera.objects.all(),
        "live_count": sum(1 for w in manager.workers.values() if w.is_alive()),
        "camera_total": Camera.objects.count(),
        "recent_errors": SystemLog.objects.filter(level="error")[:4],
        "selected_camera": camera_id, "date_from": request.GET.get("from", ""), "date_to": request.GET.get("to", ""),
    }
    return render(request, "traffic/dashboard.html", ctx)
