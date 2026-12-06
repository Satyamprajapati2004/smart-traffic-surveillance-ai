"""CSV and PDF report generation."""
import csv
import io
from typing import Iterable

from django.http import HttpResponse

from ..models import CountingEvent, PlateRecord, VehicleDetection, VehicleTrack, Violation
from . import analytics
from .pdf_report import build_summary_pdf


def _csv_response(filename: str, header: list, rows: Iterable[list]) -> HttpResponse:
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    resp.write("\ufeff")  # BOM so Excel on Windows opens UTF-8 correctly
    w = csv.writer(resp)
    w.writerow(header)
    w.writerows(rows)
    return resp


def _f(qs, camera_id, start, end, field):
    if camera_id:
        qs = qs.filter(camera_id=camera_id)
    return analytics._rng(qs, field, start, end)


def csv_report(kind: str, camera_id=None, start=None, end=None):
    fmt = lambda d: d.strftime("%Y-%m-%d %H:%M:%S") if d else ""
    if kind == "violations":
        qs = _f(Violation.objects.select_related("camera", "reviewed_by"), camera_id, start, end, "detected_at")
        return _csv_response("violations.csv", ["id", "detected_at", "camera", "type", "vehicle", "track", "plate", "confidence",
                                                "status", "reviewed_by", "review_note", "description"],
                             ([v.pk, fmt(v.detected_at), v.camera or "", v.get_violation_type_display(), v.vehicle_type, v.track_id or "",
                               v.plate_text, round(v.confidence, 3), v.status, v.reviewed_by or "", v.review_note, v.description]
                              for v in qs.iterator()))
    if kind == "plates":
        qs = _f(PlateRecord.objects.select_related("camera"), camera_id, start, end, "detected_at")
        return _csv_response("plates.csv", ["id", "detected_at", "camera", "plate", "ocr_text", "confidence", "valid_format", "status"],
                             ([p.pk, fmt(p.detected_at), p.camera or "", p.final_text, p.plate_text, round(p.confidence, 3),
                               p.is_valid_format, p.status] for p in qs.iterator()))
    if kind == "tracks":
        qs = _f(VehicleTrack.objects.select_related("camera"), camera_id, start, end, "first_seen")
        return _csv_response("tracks.csv", ["id", "first_seen", "last_seen", "camera", "track_id", "type", "lane", "max_confidence", "plate"],
                             ([t.pk, fmt(t.first_seen), fmt(t.last_seen), t.camera or "", t.track_id, t.vehicle_type, t.lane,
                               round(t.max_confidence, 3), t.plate_text] for t in qs.iterator()))
    if kind == "counts":
        qs = _f(CountingEvent.objects.select_related("camera"), camera_id, start, end, "occurred_at")
        return _csv_response("counts.csv", ["id", "time", "camera", "line", "direction", "lane", "type", "track"],
                             ([c.pk, fmt(c.occurred_at), c.camera or "", c.line_name, c.direction, c.lane, c.vehicle_type, c.track_number]
                              for c in qs.iterator()))
    if kind == "detections":
        qs = _f(VehicleDetection.objects.select_related("camera"), camera_id, start, end, "created_at")
        return _csv_response("detections.csv", ["id", "time", "camera", "track", "type", "confidence", "lane", "x1", "y1", "x2", "y2"],
                             ([d.pk, fmt(d.created_at), d.camera or "", d.track_id, d.vehicle_type, round(d.confidence, 3), d.lane,
                               round(d.x1), round(d.y1), round(d.x2), round(d.y2)] for d in qs.iterator()))
    if kind == "summary":
        t = analytics.totals(camera_id, start, end)
        rows = [["unique_vehicles", t["unique_vehicles"]], ["detections", t["detections"]], ["plates", t["plates"]],
                ["violations", t["violations"]], ["line_crossings", t["crossings"]]] + [[f"type_{k}", v] for k, v in t["by_type"].items()]
        return _csv_response("summary.csv", ["metric", "value"], rows)
    return None


def pdf_report(camera_id=None, start=None, end=None, job=None) -> HttpResponse:
    t = analytics.totals(camera_id, start, end)
    ch = analytics.charts(camera_id, start, end)
    vi = _f(Violation.objects.select_related("camera"), camera_id, start, end, "detected_at")
    if job is not None:
        vi = vi.filter(job=job)
    sections = [
        {"heading": "Totals", "table": [["Metric", "Value"], ["Unique vehicles tracked", t["unique_vehicles"]],
                                        ["Sampled vehicle detections", t["detections"]], ["Plates recognised", t["plates"]],
                                        ["Plates with valid Indian format", t["plates_valid"]], ["Line crossings (in / out)", f'{t["crossings_in"]} / {t["crossings_out"]}'],
                                        ["Violation events", t["violations"]], ["Violations awaiting review", t["violations_pending"]]]},
        {"heading": "Vehicles by type", "table": [["Type", "Unique vehicles"]] + [[k, v] for k, v in t["by_type"].items()]},
        {"heading": "Violations by category", "table": [["Category", "Events"]] + list(zip(ch["violation_types"]["labels"], ch["violation_types"]["values"]))},
        {"heading": "Camera-wise statistics", "table": [["Camera", "Vehicles", "Plates", "Violations", "Crossings"]] +
                                                       [[c["name"], c["vehicles"], c["plates"], c["violations"], c["crossings"]] for c in ch["cameras"]]},
        {"heading": "Lane-wise crossings", "table": [["Lane", "Crossings"]] + list(zip(ch["lanes"]["labels"], ch["lanes"]["values"]))},
        {"heading": "Recent violation events (max 40)", "note": "All events are candidates until confirmed by a human reviewer.",
         "table": [["Time", "Camera", "Type", "Plate", "Status"]] + [[v.detected_at.strftime("%Y-%m-%d %H:%M"), str(v.camera or "-"), v.get_violation_type_display(),
                                                                    v.plate_text or "n/a", v.status] for v in vi[:40]]},
    ]
    buf = io.BytesIO()
    build_summary_pdf(buf, "Traffic Analytics Report" if not job else f"Report: {job.title}",
                      f"Period: {start or 'all'} to {end or 'now'}", sections)
    resp = HttpResponse(buf.getvalue(), content_type="application/pdf")
    resp["Content-Disposition"] = 'attachment; filename="traffic_report.pdf"'
    return resp
