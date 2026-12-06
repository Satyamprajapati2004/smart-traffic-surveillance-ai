"""Database models. Definition order matters: each model only references models defined above it."""
from django.conf import settings
from django.db import models
from django.utils import timezone

ROLE_ADMIN, ROLE_OPERATOR = "admin", "operator"


def is_admin(user) -> bool:
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser:
        return True
    profile = getattr(user, "profile", None)
    return bool(profile and profile.role == ROLE_ADMIN)


class UserProfile(models.Model):
    ROLES = [(ROLE_ADMIN, "Administrator"), (ROLE_OPERATOR, "Operator")]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=16, choices=ROLES, default=ROLE_OPERATOR)
    phone = models.CharField(max_length=32, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.user} ({self.get_role_display()})"


class Camera(models.Model):
    SOURCES = [("rtsp", "CCTV / IP camera (RTSP)"), ("webcam", "USB / laptop webcam")]
    STATUS = [("offline", "Offline"), ("connecting", "Connecting"), ("online", "Online"),
              ("reconnecting", "Reconnecting"), ("error", "Error")]
    name = models.CharField(max_length=120, unique=True)
    location = models.CharField(max_length=200, blank=True)
    source_type = models.CharField(max_length=10, choices=SOURCES, default="rtsp")
    stream_url = models.CharField(max_length=500, blank=True, help_text="RTSP URL without credentials")
    username = models.CharField(max_length=100, blank=True)
    password_enc = models.TextField(blank=True)
    webcam_index = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=14, choices=STATUS, default="offline")
    last_error = models.TextField(blank=True)
    last_seen = models.DateTimeField(null=True, blank=True)
    enabled = models.BooleanField(default=True)
    config = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="cameras_created")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def set_credentials(self, url: str, username: str = "", password: str = None) -> None:
        """Store the URL without credentials; password is encrypted. password=None keeps the existing one."""
        from .crypto import encrypt_secret
        from .pipeline.capture import split_credentials
        base, u, p = split_credentials(url or "")
        self.stream_url = base
        self.username = username or u
        if password:
            self.password_enc = encrypt_secret(password)
        elif p:
            self.password_enc = encrypt_secret(p)

    def build_stream_url(self) -> str:
        """Full URL with credentials - ONLY for handing to OpenCV. Never render or log the result."""
        from .crypto import decrypt_secret
        from .pipeline.capture import inject_credentials
        return inject_credentials(self.stream_url, self.username, decrypt_secret(self.password_enc))

    def secrets(self):
        from .crypto import decrypt_secret
        return tuple(s for s in (decrypt_secret(self.password_enc), self.username) if s)

    @property
    def masked_url(self) -> str:
        from .pipeline.capture import mask_url
        return mask_url(self.stream_url) if self.stream_url else ""

    @property
    def has_password(self) -> bool:
        return bool(self.password_enc)


class VideoJob(models.Model):
    STATUS = [("uploaded", "Uploaded"), ("queued", "Queued"), ("processing", "Processing"),
              ("completed", "Completed"), ("failed", "Failed"), ("cancelled", "Cancelled / interrupted")]
    title = models.CharField(max_length=160)
    video = models.FileField(upload_to="videos/%Y/%m/")
    status = models.CharField(max_length=20, choices=STATUS, default="uploaded")
    created_at = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    total_frames = models.PositiveIntegerField(default=0)
    processed_frames = models.PositiveIntegerField(default=0)
    progress = models.PositiveSmallIntegerField(default=0)
    avg_fps = models.FloatField(default=0)
    camera = models.ForeignKey(Camera, null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="video_jobs")
    config = models.JSONField(default=dict, blank=True)
    annotated_video = models.FileField(upload_to="annotated/%Y/%m/", blank=True)
    cancel_requested = models.BooleanField(default=False)
    recording_started_at = models.DateTimeField(null=True, blank=True)
    summary = models.JSONField(default=dict, blank=True)
    celery_task_id = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    @property
    def is_active(self):
        return self.status in ("queued", "processing")


class TrackingSession(models.Model):
    MODES = [("video", "Video upload"), ("webcam", "Webcam"), ("rtsp", "CCTV / RTSP")]
    STATUS = [("running", "Running"), ("completed", "Completed"), ("interrupted", "Interrupted"), ("failed", "Failed")]
    mode = models.CharField(max_length=10, choices=MODES)
    camera = models.ForeignKey(Camera, null=True, blank=True, on_delete=models.SET_NULL, related_name="sessions")
    job = models.ForeignKey(VideoJob, null=True, blank=True, on_delete=models.CASCADE, related_name="sessions")
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUS, default="running")
    frames_processed = models.PositiveIntegerField(default=0)
    avg_fps = models.FloatField(default=0)
    detector_backend = models.CharField(max_length=24, blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.get_mode_display()} session #{self.pk}"


class VehicleTrack(models.Model):
    """One physical vehicle as followed by the tracker during one session (unique tracked vehicle)."""
    session = models.ForeignKey(TrackingSession, on_delete=models.CASCADE, related_name="tracks")
    camera = models.ForeignKey(Camera, null=True, blank=True, on_delete=models.SET_NULL, related_name="tracks")
    track_id = models.PositiveIntegerField()
    vehicle_type = models.CharField(max_length=20, default="auto")
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)
    first_seconds = models.FloatField(default=0)
    last_seconds = models.FloatField(default=0)
    lane = models.CharField(max_length=60, blank=True)
    max_confidence = models.FloatField(default=0)
    frames_seen = models.PositiveIntegerField(default=0)
    plate_text = models.CharField(max_length=32, blank=True)

    class Meta:
        ordering = ["-first_seen"]
        constraints = [models.UniqueConstraint(fields=["session", "track_id"], name="uniq_track_per_session")]
        indexes = [models.Index(fields=["first_seen"], name="track_first_seen_idx"),
                   models.Index(fields=["camera", "first_seen"], name="track_cam_first_idx")]


class VehicleDetection(models.Model):
    VEHICLE_TYPES = [("car", "Car"), ("motorcycle", "Motorcycle"), ("bus", "Bus"), ("truck", "Truck"),
                     ("bicycle", "Bicycle"), ("auto", "Auto-rickshaw / other")]
    job = models.ForeignKey(VideoJob, null=True, blank=True, on_delete=models.CASCADE, related_name="detections")
    session = models.ForeignKey(TrackingSession, null=True, blank=True, on_delete=models.CASCADE,
                                related_name="detections")
    camera = models.ForeignKey(Camera, null=True, blank=True, on_delete=models.SET_NULL, related_name="detections")
    track_id = models.CharField(max_length=64, blank=True, db_index=True)
    vehicle_type = models.CharField(max_length=20, choices=VEHICLE_TYPES, default="auto")
    confidence = models.FloatField(default=0)
    frame_number = models.PositiveIntegerField(default=0)
    timestamp_seconds = models.FloatField(default=0)
    lane = models.CharField(max_length=60, blank=True)
    x1 = models.FloatField(default=0)
    y1 = models.FloatField(default=0)
    x2 = models.FloatField(default=0)
    y2 = models.FloatField(default=0)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["vehicle_type", "created_at"], name="det_type_created_idx"),
                   models.Index(fields=["camera", "created_at"], name="det_cam_created_idx")]


class CountingEvent(models.Model):
    DIRECTIONS = [("in", "In"), ("out", "Out")]
    session = models.ForeignKey(TrackingSession, on_delete=models.CASCADE, related_name="counts")
    camera = models.ForeignKey(Camera, null=True, blank=True, on_delete=models.SET_NULL, related_name="counts")
    track = models.ForeignKey(VehicleTrack, null=True, blank=True, on_delete=models.SET_NULL, related_name="counts")
    track_number = models.PositiveIntegerField(default=0, help_text="Tracker-assigned ID within the session")
    line_name = models.CharField(max_length=60)
    direction = models.CharField(max_length=3, choices=DIRECTIONS)
    lane = models.CharField(max_length=60, blank=True)
    vehicle_type = models.CharField(max_length=20, default="auto")
    occurred_at = models.DateTimeField(default=timezone.now)
    video_seconds = models.FloatField(default=0)

    class Meta:
        ordering = ["-occurred_at"]
        indexes = [models.Index(fields=["occurred_at"], name="count_time_idx"),
                   models.Index(fields=["camera", "occurred_at"], name="count_cam_time_idx")]


class PlateRecord(models.Model):
    STATUS = [("unverified", "Unverified"), ("verified", "Verified"), ("corrected", "Corrected"),
              ("rejected", "Rejected")]
    job = models.ForeignKey(VideoJob, null=True, blank=True, on_delete=models.CASCADE, related_name="plates")
    session = models.ForeignKey(TrackingSession, null=True, blank=True, on_delete=models.CASCADE,
                                related_name="plates")
    camera = models.ForeignKey(Camera, null=True, blank=True, on_delete=models.SET_NULL, related_name="plates")
    vehicle = models.ForeignKey(VehicleDetection, null=True, blank=True, on_delete=models.SET_NULL)
    track_id = models.PositiveIntegerField(null=True, blank=True)
    plate_text = models.CharField(max_length=32, db_index=True)
    raw_text = models.CharField(max_length=64, blank=True)
    corrected_text = models.CharField(max_length=32, blank=True, db_index=True)
    confidence = models.FloatField(default=0)
    is_valid_format = models.BooleanField(default=False)
    plate_format = models.CharField(max_length=20, blank=True)
    crop = models.ImageField(upload_to="plates/%Y/%m/", blank=True)
    timestamp_seconds = models.FloatField(default=0)
    detected_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=12, choices=STATUS, default="unverified")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="plates_reviewed")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-detected_at"]
        indexes = [models.Index(fields=["detected_at"], name="plate_time_idx")]

    @property
    def final_text(self):
        return self.corrected_text or self.plate_text

    def __str__(self):
        return self.final_text


class Violation(models.Model):
    TYPES = [("red_light", "Red-light jumping"), ("wrong_way", "Wrong-way driving"), ("no_helmet", "No helmet"),
             ("no_seatbelt", "No seat belt"), ("overspeed", "Over-speeding"),
             ("restricted_zone", "Restricted-zone entry")]
    STATUS = [("review", "Needs review"), ("confirmed", "Confirmed"), ("dismissed", "Dismissed")]
    job = models.ForeignKey(VideoJob, null=True, blank=True, on_delete=models.CASCADE, related_name="violations")
    session = models.ForeignKey(TrackingSession, null=True, blank=True, on_delete=models.CASCADE,
                                related_name="violations")
    camera = models.ForeignKey(Camera, null=True, blank=True, on_delete=models.SET_NULL, related_name="violations")
    vehicle = models.ForeignKey(VehicleDetection, null=True, blank=True, on_delete=models.SET_NULL)
    track_id = models.PositiveIntegerField(null=True, blank=True)
    vehicle_type = models.CharField(max_length=20, blank=True)
    violation_type = models.CharField(max_length=24, choices=TYPES)
    description = models.TextField(blank=True)
    evidence = models.ImageField(upload_to="evidence/%Y/%m/", blank=True)
    confidence = models.FloatField(default=0)
    plate_text = models.CharField(max_length=32, blank=True, db_index=True)
    timestamp_seconds = models.FloatField(default=0)
    detected_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=16, choices=STATUS, default="review")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="violations_reviewed")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    extra = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-detected_at"]
        indexes = [models.Index(fields=["status", "detected_at"], name="viol_status_time_idx"),
                   models.Index(fields=["violation_type", "detected_at"], name="viol_type_time_idx"),
                   models.Index(fields=["camera", "detected_at"], name="viol_cam_time_idx")]


class Evidence(models.Model):
    KINDS = [("violation", "Violation"), ("plate", "Number plate"), ("snapshot", "Snapshot")]
    kind = models.CharField(max_length=12, choices=KINDS)
    image = models.ImageField(upload_to="evidence_gallery/%Y/%m/")
    camera = models.ForeignKey(Camera, null=True, blank=True, on_delete=models.SET_NULL, related_name="evidence")
    violation = models.ForeignKey(Violation, null=True, blank=True, on_delete=models.CASCADE,
                                  related_name="evidence_items")
    plate = models.ForeignKey(PlateRecord, null=True, blank=True, on_delete=models.CASCADE,
                              related_name="evidence_items")
    caption = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["kind", "created_at"], name="evid_kind_time_idx")]


class AnalyticsRecord(models.Model):
    """Hourly count of unique tracked vehicles per source and vehicle type (feeds the reports)."""
    scope_key = models.CharField(max_length=40)
    camera = models.ForeignKey(Camera, null=True, blank=True, on_delete=models.CASCADE, related_name="analytics")
    job = models.ForeignKey(VideoJob, null=True, blank=True, on_delete=models.CASCADE, related_name="analytics")
    bucket = models.DateTimeField()
    vehicle_type = models.CharField(max_length=20)
    count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-bucket"]
        constraints = [models.UniqueConstraint(fields=["scope_key", "bucket", "vehicle_type"],
                                               name="uniq_analytics_bucket")]
        indexes = [models.Index(fields=["bucket"], name="analytics_bucket_idx")]


class SystemLog(models.Model):
    LEVELS = [("info", "Info"), ("warning", "Warning"), ("error", "Error")]
    level = models.CharField(max_length=8, choices=LEVELS, default="info")
    source = models.CharField(max_length=60, blank=True)
    message = models.TextField()
    camera = models.ForeignKey(Camera, null=True, blank=True, on_delete=models.SET_NULL, related_name="logs")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["level", "created_at"], name="log_level_time_idx")]


class SystemSetting(models.Model):
    key = models.CharField(max_length=64, unique=True)
    value = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.key}={self.value}"
