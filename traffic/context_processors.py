from .models import Violation, is_admin


def globals(request):
    ctx = {"APP_NAME": "SmartTraffic AI", "is_admin": False, "pending_violations": 0}
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        ctx["is_admin"] = is_admin(user)
        ctx["pending_violations"] = Violation.objects.filter(status="review").count()
    return ctx
