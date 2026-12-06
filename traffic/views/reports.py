from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render

from ..models import Camera
from ..services import analytics, reports
from .common import date_range, to_int


@login_required
def analytics_page(request):
    cam = to_int(request.GET.get("camera"))
    start, end = date_range(request)
    return render(request, "traffic/analytics.html", {
        "totals": analytics.totals(cam, start, end), "charts": analytics.charts(cam, start, end),
        "cameras": Camera.objects.all(), "selected_camera": cam, "date_from": request.GET.get("from", ""),
        "date_to": request.GET.get("to", ""), "report_kinds": ["summary", "detections", "tracks", "counts", "plates", "violations"]})


@login_required
def report_csv(request, kind):
    cam = to_int(request.GET.get("camera"))
    start, end = date_range(request)
    resp = reports.csv_report(kind, cam, start, end)
    if resp is None:
        raise Http404("Unknown report type")
    return resp


@login_required
def report_pdf(request):
    cam = to_int(request.GET.get("camera"))
    start, end = date_range(request)
    return reports.pdf_report(cam, start, end)
