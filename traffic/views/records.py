from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import PlateCorrectionForm, ViolationReviewForm
from ..models import (Camera, CountingEvent, Evidence, PlateRecord, VehicleDetection, VehicleTrack, Violation)
from ..permissions import admin_required
from ..services import analytics
from .common import date_range, paginate, safe_redirect, to_int


def _apply_common(qs, request, field):
    cam = to_int(request.GET.get("camera"))
    start, end = date_range(request)
    if cam:
        qs = qs.filter(camera_id=cam)
    return analytics._rng(qs, field, start, end)


@login_required
def vehicles(request):
    qs = _apply_common(VehicleDetection.objects.select_related("camera"), request, "created_at")
    vt = request.GET.get("type")
    if vt:
        qs = qs.filter(vehicle_type=vt)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(track_id__icontains=q) | Q(lane__icontains=q))
    return render(request, "traffic/vehicles.html", {"page": paginate(request, qs), "types": VehicleDetection.VEHICLE_TYPES,
                                                     "cameras": Camera.objects.all(), "total": qs.count()})


@login_required
def tracking(request):
    tracks = _apply_common(VehicleTrack.objects.select_related("camera", "session"), request, "first_seen")
    vt = request.GET.get("type")
    if vt:
        tracks = tracks.filter(vehicle_type=vt)
    counts = _apply_common(CountingEvent.objects.all(), request, "occurred_at")
    line_rows = counts.values("line_name", "direction").annotate(n=Count("id")).order_by("line_name", "direction")
    lines = {}
    for r in line_rows:
        lines.setdefault(r["line_name"], {"in": 0, "out": 0})[r["direction"]] = r["n"]
    lane_rows = counts.exclude(lane="").values("lane", "vehicle_type").annotate(n=Count("id")).order_by("lane")
    lanes = {}
    for r in lane_rows:
        lanes.setdefault(r["lane"], {})[r["vehicle_type"]] = r["n"]
    return render(request, "traffic/tracking.html", {"page": paginate(request, tracks), "lines": lines, "lanes": lanes,
                                                     "types": VehicleDetection.VEHICLE_TYPES, "cameras": Camera.objects.all(),
                                                     "recent_counts": counts.select_related("camera")[:15]})


@login_required
def anpr(request):
    qs = _apply_common(PlateRecord.objects.select_related("camera", "reviewed_by"), request, "detected_at")
    q = request.GET.get("q", "").strip().upper().replace(" ", "")
    if q:
        qs = qs.filter(Q(plate_text__icontains=q) | Q(corrected_text__icontains=q))
    st = request.GET.get("status")
    if st:
        qs = qs.filter(status=st)
    if request.GET.get("valid") == "1":
        qs = qs.filter(is_valid_format=True)
    return render(request, "traffic/anpr.html", {"page": paginate(request, qs, 20), "statuses": PlateRecord.STATUS,
                                                 "cameras": Camera.objects.all(), "q": request.GET.get("q", ""),
                                                 "correction_form": PlateCorrectionForm()})


@login_required
@require_POST
def plate_review(request, pk, action):
    plate = get_object_or_404(PlateRecord, pk=pk)
    if action == "verify":
        plate.status = "verified"
    elif action == "reject":
        plate.status = "rejected"
    elif action == "correct":
        form = PlateCorrectionForm(request.POST)
        if not form.is_valid():
            messages.error(request, "; ".join(form.errors.get("corrected_text", ["Invalid plate"])))
            return redirect("anpr")
        plate.corrected_text, plate.status = form.cleaned_data["corrected_text"], "corrected"
    else:
        messages.error(request, "Unknown action.")
        return redirect("anpr")
    plate.reviewed_by, plate.reviewed_at = request.user, timezone.now()
    plate.save()
    if plate.session_id and plate.track_id and plate.final_text:   # keep the track record consistent with the review
        VehicleTrack.objects.filter(session_id=plate.session_id, track_id=plate.track_id).update(plate_text=plate.final_text)
    if plate.status in ("verified", "corrected") and plate.session_id and plate.track_id:
        Violation.objects.filter(session_id=plate.session_id, track_id=plate.track_id, plate_text="").update(
            plate_text=plate.final_text)
    messages.success(request, f"Plate marked {plate.status}.")
    return safe_redirect(request, "anpr")


@login_required
def plate_history(request, plate):
    plate = plate.upper().replace(" ", "")
    plates = PlateRecord.objects.filter(Q(plate_text=plate) | Q(corrected_text=plate)).select_related("camera")
    viols = Violation.objects.filter(plate_text=plate).select_related("camera")
    return render(request, "traffic/plate_history.html", {"plate": plate, "plates": plates[:100], "violations": viols[:100]})


@login_required
def violations(request):
    qs = _apply_common(Violation.objects.select_related("camera", "reviewed_by"), request, "detected_at")
    for key, field in (("status", "status"), ("type", "violation_type")):
        if request.GET.get(key):
            qs = qs.filter(**{field: request.GET[key]})
    q = request.GET.get("q", "").strip().upper().replace(" ", "")
    if q:
        qs = qs.filter(plate_text__icontains=q)
    return render(request, "traffic/violations.html", {"page": paginate(request, qs, 15), "statuses": Violation.STATUS,
                                                       "types": Violation.TYPES, "cameras": Camera.objects.all(),
                                                       "review_form": ViolationReviewForm(), "q": request.GET.get("q", "")})


@login_required
def violation_detail(request, pk):
    v = get_object_or_404(Violation.objects.select_related("camera", "reviewed_by", "job"), pk=pk)
    same_plate = Violation.objects.filter(plate_text=v.plate_text).exclude(pk=pk)[:10] if v.plate_text else []
    return render(request, "traffic/violation_detail.html", {"v": v, "same_plate": same_plate, "review_form": ViolationReviewForm()})


@admin_required
@require_POST
def update_violation(request, pk, status=None):
    """Human verification workflow: administrators confirm or dismiss detected events."""
    v = get_object_or_404(Violation, pk=pk)
    form = ViolationReviewForm({"action": status or request.POST.get("action"), "note": request.POST.get("note", "")})
    if not form.is_valid():
        messages.error(request, "Invalid review action.")
        return redirect("violations")
    v.status = form.cleaned_data["action"]
    v.review_note = form.cleaned_data["note"] or v.review_note
    v.reviewed_by, v.reviewed_at = (request.user, timezone.now()) if v.status != "review" else (None, None)
    v.save()
    messages.success(request, f"Violation #{v.pk} marked {v.get_status_display().lower()}.")
    return safe_redirect(request, "violations")


@login_required
def evidence_gallery(request):
    qs = _apply_common(Evidence.objects.select_related("camera", "violation", "plate"), request, "created_at")
    if request.GET.get("kind"):
        qs = qs.filter(kind=request.GET["kind"])
    return render(request, "traffic/evidence.html", {"page": paginate(request, qs, 24), "kinds": Evidence.KINDS,
                                                     "cameras": Camera.objects.all()})
