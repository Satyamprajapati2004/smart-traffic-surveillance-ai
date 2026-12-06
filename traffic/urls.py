from django.urls import path

from .views import admin_pages, api, cameras, dashboard, jobs, live, records, reports

urlpatterns = [
    path("", dashboard.dashboard, name="dashboard"),
    # Mode 1: video upload
    path("surveillance/", jobs.surveillance, name="surveillance"),
    path("jobs/<int:pk>/", jobs.job_detail, name="job_detail"),
    path("jobs/<int:pk>/status/", jobs.job_status, name="job_status"),
    path("jobs/<int:pk>/cancel/", jobs.job_cancel, name="job_cancel"),
    path("jobs/<int:pk>/rerun/", jobs.job_rerun, name="job_rerun"),
    path("jobs/<int:pk>/delete/", jobs.job_delete, name="job_delete"),
    path("jobs/<int:pk>/evidence.zip", jobs.job_evidence_zip, name="job_evidence_zip"),
    path("jobs/<int:pk>/report.pdf", jobs.job_report, name="job_report"),
    # Mode 2: webcam, Mode 3: CCTV
    path("live/", live.live_surveillance, name="live"),
    path("webcam/", live.webcam_monitor, name="webcam"),
    path("webcam/start/", live.webcam_start, name="webcam_start"),
    path("cameras/", cameras.camera_list, name="camera_list"),
    path("cameras/add/", cameras.camera_add, name="camera_add"),
    path("cameras/<int:pk>/", cameras.camera_detail, name="camera_detail"),
    path("cameras/<int:pk>/edit/", cameras.camera_edit, name="camera_edit"),
    path("cameras/<int:pk>/delete/", cameras.camera_delete, name="camera_delete"),
    path("cameras/<int:pk>/test/", cameras.camera_test, name="camera_test"),
    path("cameras/<int:pk>/start/", live.camera_start, name="camera_start"),
    path("cameras/<int:pk>/stop/", live.camera_stop, name="camera_stop"),
    path("cameras/<int:pk>/reconnect/", live.camera_reconnect, name="camera_reconnect"),
    path("stream/<int:pk>.mjpg", live.mjpeg_stream, name="mjpeg_stream"),
    # Records
    path("vehicles/", records.vehicles, name="vehicles"),
    path("tracking/", records.tracking, name="tracking"),
    path("anpr/", records.anpr, name="anpr"),
    path("anpr/<int:pk>/<str:action>/", records.plate_review, name="plate_review"),
    path("anpr/history/<str:plate>/", records.plate_history, name="plate_history"),
    path("violations/", records.violations, name="violations"),
    path("violations/<int:pk>/", records.violation_detail, name="violation_detail"),
    path("violations/<int:pk>/status/<str:status>/", records.update_violation, name="update_violation"),
    path("violations/<int:pk>/review/", records.update_violation, name="review_violation"),
    path("evidence/", records.evidence_gallery, name="evidence"),
    # Analytics & reports
    path("analytics/", reports.analytics_page, name="analytics"),
    path("reports/csv/<str:kind>/", reports.report_csv, name="report_csv"),
    path("reports/pdf/", reports.report_pdf, name="report_pdf"),
    # Administration
    path("users/", admin_pages.user_list, name="user_list"),
    path("users/add/", admin_pages.user_add, name="user_add"),
    path("users/<int:pk>/edit/", admin_pages.user_edit, name="user_edit"),
    path("settings/", admin_pages.system_settings, name="system_settings"),
    path("logs/", admin_pages.system_logs, name="system_logs"),
    # JSON API
    path("api/live/status/", live.live_status, name="api_live_status"),
    path("api/cameras/<int:pk>/stats/", live.camera_stats, name="api_camera_stats"),
    path("api/webcams/", live.api_webcams, name="api_webcams"),
    path("api/notifications/", api.notifications, name="api_notifications"),
    path("api/cameras/<int:pk>/signal/", api.api_signal, name="api_signal"),
    path("api/cameras/<int:pk>/speed/", api.api_speed, name="api_speed"),
]
