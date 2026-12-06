"""Aggregation queries for the dashboard, analytics page and reports."""
from datetime import timedelta
from typing import Any, Dict, Optional

from django.db.models import Count, Sum
from django.db.models.functions import ExtractHour, ExtractWeekDay, TruncDate, TruncHour, TruncMonth, TruncWeek
from django.utils import timezone

from ..models import (AnalyticsRecord, Camera, CountingEvent, PlateRecord, VehicleDetection, VehicleTrack, Violation)

TYPES = ["car", "motorcycle", "bus", "truck", "bicycle", "auto"]


def _rng(qs, field, start, end):
    if start:
        qs = qs.filter(**{f"{field}__gte": start})
    if end:
        qs = qs.filter(**{f"{field}__lt": end + timedelta(days=1)})
    return qs


def _series(qs, trunc, label_fmt):
    rows = qs.annotate(p=trunc("bucket")).values("p").annotate(total=Sum("count")).order_by("p")
    return {"labels": [r["p"].strftime(label_fmt) if r["p"] else "" for r in rows], "values": [r["total"] or 0 for r in rows]}


def totals(camera_id: Optional[int] = None, start=None, end=None) -> Dict[str, Any]:
    tr = _rng(VehicleTrack.objects.all(), "first_seen", start, end)
    det = _rng(VehicleDetection.objects.all(), "created_at", start, end)
    pl = _rng(PlateRecord.objects.all(), "detected_at", start, end)
    vi = _rng(Violation.objects.all(), "detected_at", start, end)
    ce = _rng(CountingEvent.objects.all(), "occurred_at", start, end)
    if camera_id:
        tr, det, pl, vi, ce = (q.filter(camera_id=camera_id) for q in (tr, det, pl, vi, ce))
    by_type = {r["vehicle_type"]: r["n"] for r in tr.values("vehicle_type").annotate(n=Count("id"))}
    return {
        "detections": det.count(), "unique_vehicles": tr.count(), "plates": pl.count(),
        "plates_valid": pl.filter(is_valid_format=True).count(), "violations": vi.count(),
        "violations_pending": vi.filter(status="review").count(), "crossings": ce.count(),
        "crossings_in": ce.filter(direction="in").count(), "crossings_out": ce.filter(direction="out").count(),
        "by_type": {t: by_type.get(t, 0) for t in TYPES},
    }


def charts(camera_id: Optional[int] = None, start=None, end=None) -> Dict[str, Any]:
    now = timezone.now()
    ar = AnalyticsRecord.objects.all()
    if camera_id:
        ar = ar.filter(camera_id=camera_id)
    ar_range = _rng(ar, "bucket", start, end) if (start or end) else ar
    hourly_src = ar.filter(bucket__gte=now - timedelta(hours=24)) if not (start or end) else ar_range
    out: Dict[str, Any] = {
        "hourly": _series(hourly_src, TruncHour, "%d %b %H:00"),
        "daily": _series(ar_range if (start or end) else ar.filter(bucket__gte=now - timedelta(days=30)), TruncDate, "%d %b"),
        "weekly": _series(ar.filter(bucket__gte=now - timedelta(weeks=12)), TruncWeek, "%d %b"),
        "monthly": _series(ar.filter(bucket__gte=now - timedelta(days=365)), TruncMonth, "%b %Y"),
    }
    vi = _rng(Violation.objects.all(), "detected_at", start, end)
    ce = _rng(CountingEvent.objects.exclude(lane=""), "occurred_at", start, end)
    if camera_id:
        vi, ce = vi.filter(camera_id=camera_id), ce.filter(camera_id=camera_id)
    labels = dict(Violation.TYPES)
    vrows = vi.values("violation_type").annotate(n=Count("id")).order_by("-n")
    out["violation_types"] = {"labels": [labels.get(r["violation_type"], r["violation_type"]) for r in vrows],
                              "values": [r["n"] for r in vrows]}
    srows = vi.values("status").annotate(n=Count("id"))
    out["violation_status"] = {"labels": [r["status"] for r in srows], "values": [r["n"] for r in srows]}
    lrows = ce.values("lane").annotate(n=Count("id")).order_by("lane")
    out["lanes"] = {"labels": [r["lane"] for r in lrows], "values": [r["n"] for r in lrows]}
    # density: hour-of-day x weekday heat map (unique vehicles)
    dens = ar_range.annotate(h=ExtractHour("bucket"), d=ExtractWeekDay("bucket")).values("h", "d").annotate(n=Sum("count"))
    out["density"] = [{"x": r["h"], "y": r["d"], "n": r["n"] or 0} for r in dens]
    cams = []
    for cam in Camera.objects.all():
        t = totals(cam.pk, start, end)
        cams.append({"id": cam.pk, "name": cam.name, "vehicles": t["unique_vehicles"], "plates": t["plates"],
                     "violations": t["violations"], "crossings": t["crossings"]})
    out["cameras"] = cams
    return out


def recent_hourly_by_type(hours: int = 24) -> Dict[str, Any]:
    since = timezone.now() - timedelta(hours=hours)
    rows = (AnalyticsRecord.objects.filter(bucket__gte=since).annotate(p=TruncHour("bucket"))
            .values("p", "vehicle_type").annotate(n=Sum("count")).order_by("p"))
    labels = sorted({r["p"] for r in rows})
    idx = {l: i for i, l in enumerate(labels)}
    data = {t: [0] * len(labels) for t in TYPES}
    for r in rows:
        data.setdefault(r["vehicle_type"], [0] * len(labels))[idx[r["p"]]] = r["n"]
    return {"labels": [l.strftime("%H:00") for l in labels], "datasets": data}
