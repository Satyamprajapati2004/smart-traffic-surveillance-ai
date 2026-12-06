from django.contrib import admin

from . import models

for m in (models.UserProfile, models.TrackingSession, models.VehicleTrack, models.CountingEvent, models.Evidence,
          models.AnalyticsRecord, models.SystemSetting):
    admin.site.register(m)


@admin.register(models.Camera)
class CameraAdmin(admin.ModelAdmin):
    list_display = ("name", "source_type", "location", "status", "enabled")
    exclude = ("password_enc",)            # credentials are never displayed
    readonly_fields = ("stream_url",)


@admin.register(models.VideoJob)
class VideoJobAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "progress", "created_at")


@admin.register(models.VehicleDetection)
class VehicleDetectionAdmin(admin.ModelAdmin):
    list_display = ("vehicle_type", "track_id", "confidence", "camera", "created_at")
    list_filter = ("vehicle_type",)


@admin.register(models.PlateRecord)
class PlateAdmin(admin.ModelAdmin):
    list_display = ("plate_text", "corrected_text", "confidence", "status", "detected_at")
    search_fields = ("plate_text", "corrected_text")


@admin.register(models.Violation)
class ViolationAdmin(admin.ModelAdmin):
    list_display = ("violation_type", "plate_text", "status", "camera", "detected_at")
    list_filter = ("violation_type", "status")


@admin.register(models.SystemLog)
class LogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "level", "source", "message")
    list_filter = ("level",)
