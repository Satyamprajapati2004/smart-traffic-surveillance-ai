# Database schema

Relational schema (SQLite by default, PostgreSQL supported). Tables are generated from `traffic/models.py`.

## Relationships (summary)
* `Camera` 1-N `TrackingSession`, `VehicleTrack`, `VehicleDetection`, `CountingEvent`, `PlateRecord`, `Violation`, `Evidence`, `SystemLog`, `AnalyticsRecord`.
* `VideoJob` 1-N `TrackingSession`; a session 1-N `VehicleTrack` (unique `(session, track_id)`), `CountingEvent`, detections, plates, violations.
* `VehicleTrack` 1-N `CountingEvent` (a vehicle is counted at most once per line).
* `Violation` / `PlateRecord` 1-N `Evidence` (images shown in the gallery).
* `UserProfile` 1-1 `auth.User` (role admin/operator); reviewers are FKs to `auth.User`.
* `AnalyticsRecord` = hourly unique-vehicle counts per source (`scope_key` = `camera:<id>` or `job:<id>`), unique per `(scope_key, bucket, vehicle_type)`.
* Camera passwords are stored only in `Camera.password_enc` (Fernet-encrypted); `stream_url` never contains credentials.
* Transactions: the persistence sink writes each batch inside `transaction.atomic()`; indexes exist on time, camera, type and status columns used by the dashboards.


## `UserProfile`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `user` | OneToOneField → User | on_delete=CASCADE; related_name='profile' |
| `role` | CharField  | max_length=16; choices: admin, operator; default='operator' |
| `phone` | CharField  | max_length=32; blank=True |
| `created_at` | DateTimeField  | default=now |

## `Camera`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `name` | CharField  | max_length=120; unique=True |
| `location` | CharField  | max_length=200; blank=True |
| `source_type` | CharField  | max_length=10; choices: rtsp, webcam; default='rtsp' |
| `stream_url` | CharField  | max_length=500; blank=True |
| `username` | CharField  | max_length=100; blank=True |
| `password_enc` | TextField  | blank=True |
| `webcam_index` | PositiveSmallIntegerField  | default=0 |
| `status` | CharField  | max_length=14; choices: offline, connecting, online, reconnecting, error; default='offline' |
| `last_error` | TextField  | blank=True |
| `last_seen` | DateTimeField  | null=True; blank=True |
| `enabled` | BooleanField  | default=True |
| `config` | JSONField  | default=dict; blank=True |
| `created_by` | ForeignKey → User | null=True; blank=True; on_delete=SET_NULL; related_name='cameras_created' |
| `created_at` | DateTimeField  | default=now |
| `updated_at` | DateTimeField  | auto_now=True |

**Meta:** ordering: name

## `VideoJob`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `title` | CharField  | max_length=160 |
| `video` | FileField  | upload_to='videos/%Y/%m/' |
| `status` | CharField  | max_length=20; choices: uploaded, queued, processing, completed, failed, cancelled; default='uploaded' |
| `created_at` | DateTimeField  | default=now |
| `started_at` | DateTimeField  | null=True; blank=True |
| `processed_at` | DateTimeField  | null=True; blank=True |
| `error_message` | TextField  | blank=True |
| `total_frames` | PositiveIntegerField  | default=0 |
| `processed_frames` | PositiveIntegerField  | default=0 |
| `progress` | PositiveSmallIntegerField  | default=0 |
| `avg_fps` | FloatField  | default=0 |
| `camera` | ForeignKey → Camera | null=True; blank=True; on_delete=SET_NULL; related_name='jobs' |
| `created_by` | ForeignKey → User | null=True; blank=True; on_delete=SET_NULL; related_name='video_jobs' |
| `config` | JSONField  | default=dict; blank=True |
| `annotated_video` | FileField  | upload_to='annotated/%Y/%m/'; blank=True |
| `cancel_requested` | BooleanField  | default=False |
| `recording_started_at` | DateTimeField  | null=True; blank=True |
| `summary` | JSONField  | default=dict; blank=True |
| `celery_task_id` | CharField  | max_length=64; blank=True |

**Meta:** ordering: -created_at

## `TrackingSession`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `mode` | CharField  | max_length=10; choices: video, webcam, rtsp |
| `camera` | ForeignKey → Camera | null=True; blank=True; on_delete=SET_NULL; related_name='sessions' |
| `job` | ForeignKey → VideoJob | null=True; blank=True; on_delete=CASCADE; related_name='sessions' |
| `started_at` | DateTimeField  | default=now |
| `ended_at` | DateTimeField  | null=True; blank=True |
| `status` | CharField  | max_length=12; choices: running, completed, interrupted, failed; default='running' |
| `frames_processed` | PositiveIntegerField  | default=0 |
| `avg_fps` | FloatField  | default=0 |
| `detector_backend` | CharField  | max_length=24; blank=True |

**Meta:** ordering: -started_at

## `VehicleTrack`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `session` | ForeignKey → TrackingSession | on_delete=CASCADE; related_name='tracks' |
| `camera` | ForeignKey → Camera | null=True; blank=True; on_delete=SET_NULL; related_name='tracks' |
| `track_id` | PositiveIntegerField  |  |
| `vehicle_type` | CharField  | max_length=20; default='auto' |
| `first_seen` | DateTimeField  | default=now |
| `last_seen` | DateTimeField  | default=now |
| `first_seconds` | FloatField  | default=0 |
| `last_seconds` | FloatField  | default=0 |
| `lane` | CharField  | max_length=60; blank=True |
| `max_confidence` | FloatField  | default=0 |
| `frames_seen` | PositiveIntegerField  | default=0 |
| `plate_text` | CharField  | max_length=32; blank=True |

**Meta:** ordering: -first_seen; index `track_first_seen_idx` on (first_seen); index `track_cam_first_idx` on (camera, first_seen); unique `uniq_track_per_session` on (session, track_id)

## `VehicleDetection`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `job` | ForeignKey → VideoJob | null=True; blank=True; on_delete=CASCADE; related_name='detections' |
| `session` | ForeignKey → TrackingSession | null=True; blank=True; on_delete=CASCADE; related_name='detections' |
| `camera` | ForeignKey → Camera | null=True; blank=True; on_delete=SET_NULL; related_name='detections' |
| `track_id` | CharField  | max_length=64; blank=True; db_index=True |
| `vehicle_type` | CharField  | max_length=20; choices: car, motorcycle, bus, truck, bicycle, auto; default='auto' |
| `confidence` | FloatField  | default=0 |
| `frame_number` | PositiveIntegerField  | default=0 |
| `timestamp_seconds` | FloatField  | default=0 |
| `lane` | CharField  | max_length=60; blank=True |
| `x1` | FloatField  | default=0 |
| `y1` | FloatField  | default=0 |
| `x2` | FloatField  | default=0 |
| `y2` | FloatField  | default=0 |
| `created_at` | DateTimeField  | default=now |

**Meta:** ordering: -created_at; index `det_type_created_idx` on (vehicle_type, created_at); index `det_cam_created_idx` on (camera, created_at)

## `CountingEvent`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `session` | ForeignKey → TrackingSession | on_delete=CASCADE; related_name='counts' |
| `camera` | ForeignKey → Camera | null=True; blank=True; on_delete=SET_NULL; related_name='counts' |
| `track` | ForeignKey → VehicleTrack | null=True; blank=True; on_delete=SET_NULL; related_name='counts' |
| `track_number` | PositiveIntegerField  | default=0 |
| `line_name` | CharField  | max_length=60 |
| `direction` | CharField  | max_length=3; choices: in, out |
| `lane` | CharField  | max_length=60; blank=True |
| `vehicle_type` | CharField  | max_length=20; default='auto' |
| `occurred_at` | DateTimeField  | default=now |
| `video_seconds` | FloatField  | default=0 |

**Meta:** ordering: -occurred_at; index `count_time_idx` on (occurred_at); index `count_cam_time_idx` on (camera, occurred_at)

## `PlateRecord`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `job` | ForeignKey → VideoJob | null=True; blank=True; on_delete=CASCADE; related_name='plates' |
| `session` | ForeignKey → TrackingSession | null=True; blank=True; on_delete=CASCADE; related_name='plates' |
| `camera` | ForeignKey → Camera | null=True; blank=True; on_delete=SET_NULL; related_name='plates' |
| `vehicle` | ForeignKey → VehicleDetection | null=True; blank=True; on_delete=SET_NULL |
| `track_id` | PositiveIntegerField  | null=True; blank=True |
| `plate_text` | CharField  | max_length=32; db_index=True |
| `raw_text` | CharField  | max_length=64; blank=True |
| `corrected_text` | CharField  | max_length=32; blank=True; db_index=True |
| `confidence` | FloatField  | default=0 |
| `is_valid_format` | BooleanField  | default=False |
| `plate_format` | CharField  | max_length=20; blank=True |
| `crop` | ImageField  | upload_to='plates/%Y/%m/'; blank=True |
| `timestamp_seconds` | FloatField  | default=0 |
| `detected_at` | DateTimeField  | default=now |
| `status` | CharField  | max_length=12; choices: unverified, verified, corrected, rejected; default='unverified' |
| `reviewed_by` | ForeignKey → User | null=True; blank=True; on_delete=SET_NULL; related_name='plates_reviewed' |
| `reviewed_at` | DateTimeField  | null=True; blank=True |
| `created_at` | DateTimeField  | default=now |

**Meta:** ordering: -detected_at; index `plate_time_idx` on (detected_at)

## `Violation`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `job` | ForeignKey → VideoJob | null=True; blank=True; on_delete=CASCADE; related_name='violations' |
| `session` | ForeignKey → TrackingSession | null=True; blank=True; on_delete=CASCADE; related_name='violations' |
| `camera` | ForeignKey → Camera | null=True; blank=True; on_delete=SET_NULL; related_name='violations' |
| `vehicle` | ForeignKey → VehicleDetection | null=True; blank=True; on_delete=SET_NULL |
| `track_id` | PositiveIntegerField  | null=True; blank=True |
| `vehicle_type` | CharField  | max_length=20; blank=True |
| `violation_type` | CharField  | max_length=24; choices: red_light, wrong_way, no_helmet, no_seatbelt, overspeed, restricted_zone |
| `description` | TextField  | blank=True |
| `evidence` | ImageField  | upload_to='evidence/%Y/%m/'; blank=True |
| `confidence` | FloatField  | default=0 |
| `plate_text` | CharField  | max_length=32; blank=True; db_index=True |
| `timestamp_seconds` | FloatField  | default=0 |
| `detected_at` | DateTimeField  | default=now |
| `status` | CharField  | max_length=16; choices: review, confirmed, dismissed; default='review' |
| `reviewed_by` | ForeignKey → User | null=True; blank=True; on_delete=SET_NULL; related_name='violations_reviewed' |
| `reviewed_at` | DateTimeField  | null=True; blank=True |
| `review_note` | TextField  | blank=True |
| `extra` | JSONField  | default=dict; blank=True |
| `created_at` | DateTimeField  | default=now |

**Meta:** ordering: -detected_at; index `viol_status_time_idx` on (status, detected_at); index `viol_type_time_idx` on (violation_type, detected_at); index `viol_cam_time_idx` on (camera, detected_at)

## `Evidence`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `kind` | CharField  | max_length=12; choices: violation, plate, snapshot |
| `image` | ImageField  | upload_to='evidence_gallery/%Y/%m/' |
| `camera` | ForeignKey → Camera | null=True; blank=True; on_delete=SET_NULL; related_name='evidence' |
| `violation` | ForeignKey → Violation | null=True; blank=True; on_delete=CASCADE; related_name='evidence_items' |
| `plate` | ForeignKey → PlateRecord | null=True; blank=True; on_delete=CASCADE; related_name='evidence_items' |
| `caption` | CharField  | max_length=200; blank=True |
| `created_at` | DateTimeField  | default=now |

**Meta:** ordering: -created_at; index `evid_kind_time_idx` on (kind, created_at)

## `AnalyticsRecord`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `scope_key` | CharField  | max_length=40 |
| `camera` | ForeignKey → Camera | null=True; blank=True; on_delete=CASCADE; related_name='analytics' |
| `job` | ForeignKey → VideoJob | null=True; blank=True; on_delete=CASCADE; related_name='analytics' |
| `bucket` | DateTimeField  |  |
| `vehicle_type` | CharField  | max_length=20 |
| `count` | PositiveIntegerField  | default=0 |

**Meta:** ordering: -bucket; index `analytics_bucket_idx` on (bucket); unique `uniq_analytics_bucket` on (scope_key, bucket, vehicle_type)

## `SystemLog`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `level` | CharField  | max_length=8; choices: info, warning, error; default='info' |
| `source` | CharField  | max_length=60; blank=True |
| `message` | TextField  |  |
| `camera` | ForeignKey → Camera | null=True; blank=True; on_delete=SET_NULL; related_name='logs' |
| `created_at` | DateTimeField  | default=now |

**Meta:** ordering: -created_at; index `log_level_time_idx` on (level, created_at)

## `SystemSetting`

| Field | Type | Options |
|---|---|---|
| `id` | BigAutoField | primary key |
| `key` | CharField  | max_length=64; unique=True |
| `value` | CharField  | max_length=255; blank=True |
| `updated_at` | DateTimeField  | auto_now=True |
