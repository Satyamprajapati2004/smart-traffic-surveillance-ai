from django.contrib import messages
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..forms import SettingsForm, UserCreateForm, UserEditForm
from ..models import SystemLog, UserProfile
from ..permissions import admin_required
from ..services.config_builder import model_status
from ..services.settings_store import set_setting
from .common import paginate

User = get_user_model()


@admin_required
def user_list(request):
    users = User.objects.select_related("profile").order_by("username")
    return render(request, "traffic/users.html", {"users": users, "form": UserCreateForm()})


@admin_required
@require_POST
def user_add(request):
    form = UserCreateForm(request.POST)
    if form.is_valid():
        u = form.save()
        messages.success(request, f"User '{u.username}' created.")
    else:
        messages.error(request, "; ".join(f"{k}: {' '.join(v)}" for k, v in form.errors.items()))
    return redirect("user_list")


@admin_required
def user_edit(request, pk):
    user = get_object_or_404(User, pk=pk)
    prof, _ = UserProfile.objects.get_or_create(user=user)
    form = UserEditForm(request.POST or None, initial={"email": user.email, "role": prof.role, "is_active": user.is_active})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if user == request.user and (not d["is_active"] or d["role"] != prof.role):
            messages.error(request, "You cannot deactivate your own account or change your own role.")
            return redirect("user_edit", pk=pk)
        user.email, user.is_active = d["email"], d["is_active"]
        if d["new_password"]:
            from django.contrib.auth.password_validation import validate_password
            from django.core.exceptions import ValidationError
            try:
                validate_password(d["new_password"], user)
                user.set_password(d["new_password"])
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
                return redirect("user_edit", pk=pk)
        user.save()
        prof.role = d["role"]
        prof.save()
        messages.success(request, "User updated.")
        return redirect("user_list")
    return render(request, "traffic/user_form.html", {"form": form, "edited": user})


@admin_required
def system_settings(request):
    form = SettingsForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        for k, v in form.cleaned_data.items():
            set_setting(k, v)
        messages.success(request, "Settings saved. Running cameras pick up changes when restarted.")
        return redirect("system_settings")
    return render(request, "traffic/settings.html", {"form": form, "models": model_status()})


@admin_required
def system_logs(request):
    qs = SystemLog.objects.select_related("camera")
    if request.GET.get("level"):
        qs = qs.filter(level=request.GET["level"])
    return render(request, "traffic/logs.html", {"page": paginate(request, qs, 40)})
