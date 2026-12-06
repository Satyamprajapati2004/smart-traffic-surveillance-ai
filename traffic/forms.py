import json
import os

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from .models import ROLE_ADMIN, ROLE_OPERATOR, Camera, PlateRecord, UserProfile, Violation
from .pipeline.config import validate_config
from .services.config_builder import default_camera_config
from .services.settings_store import DEFINITIONS, get_setting

User = get_user_model()


def _bs(form):
    for f in form.fields.values():
        w = f.widget
        if isinstance(w, forms.CheckboxInput):
            w.attrs["class"] = "form-check-input"
        elif isinstance(w, forms.Select):
            w.attrs["class"] = "form-select"
        else:
            w.attrs["class"] = (w.attrs.get("class", "") + " form-control").strip()


class JsonConfigField(forms.CharField):
    widget = forms.Textarea(attrs={"rows": 16, "spellcheck": "false", "style": "font-family:Consolas,monospace;font-size:.85rem"})

    def clean(self, value):
        value = super().clean(value)
        if not value:
            return {}
        try:
            data = json.loads(value)
        except json.JSONDecodeError as exc:
            raise forms.ValidationError(f"Invalid JSON: {exc}")
        errs = validate_config(data)
        if errs:
            raise forms.ValidationError(errs)
        return data


class CameraForm(forms.Form):
    name = forms.CharField(max_length=120)
    location = forms.CharField(max_length=200, required=False)
    source_type = forms.ChoiceField(choices=Camera.SOURCES)
    rtsp_url = forms.CharField(max_length=500, required=False, label="RTSP URL",
                               help_text="e.g. rtsp://192.168.1.20:554/stream1 - credentials are encrypted, never shown again.")
    username = forms.CharField(max_length=100, required=False)
    password = forms.CharField(required=False, widget=forms.PasswordInput(render_value=False),
                               help_text="Leave blank to keep the stored password.")
    webcam_index = forms.IntegerField(min_value=0, max_value=20, required=False, initial=0)
    enabled = forms.BooleanField(required=False, initial=True)
    config_json = JsonConfigField(required=False, label="Detection / counting / violation configuration (JSON)")

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        bound = bool(args and args[0] is not None)
        if instance is not None and not bound and "initial" not in kwargs:
            kwargs["initial"] = {"name": instance.name, "location": instance.location, "source_type": instance.source_type,
                                 "rtsp_url": instance.stream_url, "username": instance.username,
                                 "webcam_index": instance.webcam_index, "enabled": instance.enabled,
                                 "config_json": json.dumps(instance.config or default_camera_config(), indent=2)}
        elif instance is None and "initial" not in kwargs:
            kwargs["initial"] = {"config_json": json.dumps(default_camera_config(), indent=2), "enabled": True}
        super().__init__(*args, **kwargs)
        _bs(self)

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        qs = Camera.objects.filter(name__iexact=name)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A camera with this name already exists.")
        return name

    def clean(self):
        data = super().clean()
        if data.get("source_type") == "rtsp":
            url = (data.get("rtsp_url") or "").strip()
            if not url:
                self.add_error("rtsp_url", "An RTSP URL is required for CCTV cameras.")
            elif not url.lower().startswith(("rtsp://", "rtsps://", "http://", "https://")):
                self.add_error("rtsp_url", "URL must start with rtsp:// (or http:// for MJPEG cameras).")
        if data.get("webcam_index") is None:
            data["webcam_index"] = 0
        return data

    def save(self, user=None) -> Camera:
        d = self.cleaned_data
        cam = self.instance or Camera(created_by=user)
        cam.name, cam.location, cam.source_type = d["name"], d["location"], d["source_type"]
        cam.webcam_index, cam.enabled, cam.config = d["webcam_index"], d["enabled"], d["config_json"]
        if d["source_type"] == "rtsp":
            cam.set_credentials(d["rtsp_url"].strip(), d.get("username", ""), d.get("password") or None)
        else:
            cam.stream_url = ""
        cam.save()
        return cam


class VideoUploadForm(forms.Form):
    title = forms.CharField(max_length=160)
    video = forms.FileField()
    camera = forms.ModelChoiceField(Camera.objects.all(), required=False, empty_label="(none - default configuration)",
                                    help_text="Reuse a camera's counting lines, lanes and violation rules.")
    recording_started_at = forms.DateTimeField(required=False, input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"],
                                               widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
                                               help_text="When the footage was recorded (used for hourly/daily reports).")
    confidence = forms.FloatField(required=False, min_value=0.05, max_value=0.95)
    frame_stride = forms.IntegerField(required=False, min_value=1, max_value=30, help_text="Process every Nth frame.")
    config_override = JsonConfigField(required=False, label="Extra configuration override (JSON, optional)",
                                      widget=forms.Textarea(attrs={"rows": 5, "spellcheck": "false"}))

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        _bs(self)
        self.fields["video"].widget.attrs["accept"] = ",".join(settings.ALLOWED_VIDEO_EXTENSIONS)

    def clean_video(self):
        f = self.cleaned_data["video"]
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in settings.ALLOWED_VIDEO_EXTENSIONS:
            raise forms.ValidationError(f"Unsupported file type '{ext}'. Allowed: {', '.join(settings.ALLOWED_VIDEO_EXTENSIONS)}")
        if f.size > settings.MAX_UPLOAD_SIZE:
            raise forms.ValidationError(f"File too large ({f.size // 1048576} MB). Limit is {settings.MAX_UPLOAD_SIZE // 1048576} MB.")
        if f.size == 0:
            raise forms.ValidationError("The uploaded file is empty.")
        return f

    def overrides(self):
        d = self.cleaned_data
        ov = dict(d.get("config_override") or {})
        if d.get("confidence"):
            ov["confidence"] = d["confidence"]
        if d.get("frame_stride"):
            ov["frame_stride"] = d["frame_stride"]
        return ov


class SettingsForm(forms.Form):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        for key, (_d, cast, label, helptext) in DEFINITIONS.items():
            fld = forms.FloatField if cast is float else forms.IntegerField
            self.fields[key] = fld(label=label, help_text=helptext, initial=get_setting(key))
        _bs(self)

    def clean(self):
        d = super().clean()
        if "confidence" in d and not 0.05 <= d["confidence"] <= 0.95:
            self.add_error("confidence", "Must be between 0.05 and 0.95.")
        if "frame_stride" in d and not 1 <= d["frame_stride"] <= 30:
            self.add_error("frame_stride", "Must be 1-30.")
        if "max_live_cameras" in d and not 1 <= d["max_live_cameras"] <= 16:
            self.add_error("max_live_cameras", "Must be 1-16.")
        if "max_frame_width" in d and not 160 <= d["max_frame_width"] <= 3840:
            self.add_error("max_frame_width", "Must be 160-3840.")
        return d


class PlateCorrectionForm(forms.Form):
    corrected_text = forms.CharField(max_length=20, label="Correct registration number")

    def clean_corrected_text(self):
        from .pipeline.anpr import clean_plate
        t = clean_plate(self.cleaned_data["corrected_text"])
        if len(t) < 4:
            raise forms.ValidationError("Enter the full registration number (letters and digits).")
        return t


class ViolationReviewForm(forms.Form):
    action = forms.ChoiceField(choices=[("confirmed", "Confirm"), ("dismissed", "Dismiss"), ("review", "Reopen")])
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))


class UserCreateForm(UserCreationForm):
    role = forms.ChoiceField(choices=UserProfile.ROLES, initial=ROLE_OPERATOR)
    email = forms.EmailField(required=False)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        _bs(self)

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            prof, _ = UserProfile.objects.get_or_create(user=user)
            prof.role = self.cleaned_data["role"]
            prof.save()
        return user


class UserEditForm(forms.Form):
    email = forms.EmailField(required=False)
    role = forms.ChoiceField(choices=UserProfile.ROLES)
    is_active = forms.BooleanField(required=False)
    new_password = forms.CharField(required=False, widget=forms.PasswordInput(render_value=False),
                                   help_text="Leave blank to keep the current password.")

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        _bs(self)
