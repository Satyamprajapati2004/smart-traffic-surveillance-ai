import hmac
import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ..models import Violation
from ..services import live_service


@login_required
def notifications(request):
    since = int(request.GET.get("since", 0) or 0)
    latest = Violation.objects.order_by("-id").first()
    new = Violation.objects.filter(id__gt=since, status="review").select_related("camera")[:5] if since else []
    return JsonResponse({"pending": Violation.objects.filter(status="review").count(), "latest_id": latest.id if latest else 0,
                         "new": [{"id": v.id, "type": v.get_violation_type_display(), "camera": str(v.camera or ""),
                                  "plate": v.plate_text} for v in new]})


def _authorised(request) -> bool:
    """External systems (signal controller, radar) authenticate with the SIGNAL_API_KEY header; logged-in users also work."""
    key = settings.SIGNAL_API_KEY
    supplied = request.headers.get("X-API-Key", "")
    if key and supplied and hmac.compare_digest(key, supplied):
        return True
    return request.user.is_authenticated


@csrf_exempt
@require_POST
def api_signal(request, pk):
    """POST {"state": "red|yellow|green|unknown"} - feeds the live signal state used by the red-light rule."""
    if not _authorised(request):
        return JsonResponse({"error": "unauthorised"}, status=401)
    try:
        state = json.loads(request.body or b"{}").get("state", "")
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid JSON"}, status=400)
    w = live_service.get_worker(pk)
    if not w:
        return JsonResponse({"error": "camera is not running"}, status=409)
    sig = w.pipeline.rules.signal
    if sig.mode not in ("manual", "external"):
        return JsonResponse({"error": "camera signal mode must be 'manual' or 'external'"}, status=409)
    try:
        sig.set_state(state)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse({"ok": True, "state": sig.state})


@csrf_exempt
@require_POST
def api_speed(request, pk):
    """POST {"speed_kmh": 72.5} - external radar reading, assigned to the next vehicle crossing the trigger line."""
    if not _authorised(request):
        return JsonResponse({"error": "unauthorised"}, status=401)
    try:
        speed = float(json.loads(request.body or b"{}").get("speed_kmh"))
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "speed_kmh (number) required"}, status=400)
    w = live_service.get_worker(pk)
    if not w:
        return JsonResponse({"error": "camera is not running"}, status=409)
    if not w.pipeline.rules.push_speed_reading(speed):
        return JsonResponse({"error": "overspeed rule is not enabled in 'external' mode for this camera"}, status=409)
    return JsonResponse({"ok": True})
