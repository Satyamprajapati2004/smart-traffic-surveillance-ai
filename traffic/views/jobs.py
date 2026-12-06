import io
import zipfile
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..forms import VideoUploadForm
from ..permissions import admin_required
from ..models import Camera, CountingEvent, Evidence, PlateRecord, VehicleTrack, VideoJob, Violation
from ..services.jobs import enqueue_job, reap_stale_jobs
from ..services.reports import pdf_report
from .common import paginate


@login_required
def surveillance(request):
    """Video upload testing (Mode 1): upload, queue, and list processing jobs."""
    reap_stale_jobs()
    if request.method == "POST":
        form = VideoUploadForm(request.POST, request.FILES)
        if form.is_valid():
            d = form.cleaned_data
            job = VideoJob.objects.create(title=d["title"], video=d["video"], camera=d.get("camera"),
                                          created_by=request.user, config=form.overrides(),
                                          recording_started_at=d.get("recording_started_at") and
                                          (timezone.make_aware(d["recording_started_at"]) if timezone.is_naive(d["recording_started_at"]) else d["recording_started_at"]))
            mode = enqueue_job(job)
            if mode == "failed":
                messages.error(request, "The background queue is unavailable - see the job for details.")
            else:
                messages.success(request, f"Video uploaded and queued ({'Celery worker' if mode == 'celery' else 'background thread'}).")
            return redirect("job_detail", pk=job.pk)
        messages.error(request, "Please fix the errors below.")
    else:
        form = VideoUploadForm()
    jobs = paginate(request, VideoJob.objects.select_related("camera"), 10)
    return render(request, "traffic/surveillance.html", {"form": form, "jobs": jobs})


@login_required
def job_detail(request, pk):
    job = get_object_or_404(VideoJob.objects.select_related("camera"), pk=pk)
    ctx = {"job": job, "violations": Violation.objects.filter(job=job)[:20], "plates": PlateRecord.objects.filter(job=job)[:20],
           "tracks": VehicleTrack.objects.filter(session__job=job).count(),
           "summary": job.summary or {}, "counts": (job.summary or {}).get("counts", {})}
    return render(request, "traffic/job_detail.html", ctx)


@login_required
def job_status(request, pk):
    job = get_object_or_404(VideoJob, pk=pk)
    return JsonResponse({"status": job.status, "progress": job.progress, "fps": round(job.avg_fps, 1),
                         "processed": job.processed_frames, "total": job.total_frames, "error": job.error_message,
                         "active": job.is_active})


@login_required
@require_POST
def job_cancel(request, pk):
    job = get_object_or_404(VideoJob, pk=pk)
    if job.is_active:
        VideoJob.objects.filter(pk=pk).update(cancel_requested=True)
        messages.info(request, "Cancellation requested; processing stops at the next check.")
    return redirect("job_detail", pk=pk)


@login_required
@require_POST
def job_rerun(request, pk):
    job = get_object_or_404(VideoJob, pk=pk)
    if job.is_active:
        messages.warning(request, "This job is already running.")
    else:
        enqueue_job(job)
        messages.success(request, "Job queued again. New results are added alongside previous ones.")
    return redirect("job_detail", pk=pk)


@admin_required
@require_POST
def job_delete(request, pk):
    job = get_object_or_404(VideoJob, pk=pk)
    job.delete()
    messages.success(request, "Job and its results were deleted.")
    return redirect("surveillance")


@login_required
def job_evidence_zip(request, pk):
    job = get_object_or_404(VideoJob, pk=pk)
    buf = io.BytesIO()
    n = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for ev in Evidence.objects.filter(violation__job=job) | Evidence.objects.filter(plate__job=job):
            try:
                z.write(ev.image.path, f"{ev.kind}/{Path(ev.image.name).name}")
                n += 1
            except (FileNotFoundError, ValueError):
                continue
        z.writestr("README.txt", f"Evidence for job '{job.title}'. Violation images are candidates pending human review.\n")
    if n == 0:
        messages.info(request, "No evidence images exist for this job.")
        return redirect("job_detail", pk=pk)
    resp = HttpResponse(buf.getvalue(), content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="job_{pk}_evidence.zip"'
    return resp


@login_required
def job_report(request, pk):
    job = get_object_or_404(VideoJob, pk=pk)
    return pdf_report(job=job)
