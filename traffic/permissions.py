from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import is_admin


def admin_required(view):
    """Administrators only (superusers or profile role 'admin')."""
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_admin(request.user):
            raise PermissionDenied("Administrator role required.")
        return view(request, *args, **kwargs)
    return wrapper
