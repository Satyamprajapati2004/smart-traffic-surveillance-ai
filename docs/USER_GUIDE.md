# User guide

## Roles
* **Administrator** - everything: cameras, users, settings, logs, **confirm/dismiss violations**, delete jobs.
* **Operator** - upload videos, start/stop cameras, view all data, verify/correct plates, export reports.

## Pages
1. **Login** - accounts are created with `createsuperuser` or *User management*.
2. **Dashboard** - totals (sampled detections, unique tracked vehicles, line crossings, plates, violations), per-type counts, hourly chart, mix, violation categories, camera-wise statistics, latest events. Filter by camera/date.
3. **Live surveillance** - grid of cameras with live annotated feeds, FPS/latency, in/out counts, start/stop/reconnect.
4. **Video upload** (Mode 1) - choose a video, optionally a camera whose configuration (lines, lanes, rules) should be reused, the recording start time (so hourly reports are meaningful), confidence and frame stride. Processing runs in the background; the job page shows progress, the annotated video, counts, module status, PDF report and an evidence ZIP.
5. **Webcam monitoring** (Mode 2) - *Detect* probes cameras attached to the server computer, *Start* begins processing, with live FPS, latency, CPU/RAM, in/out and tracked-ID counters.
6. **CCTV / IP cameras** (Mode 3) - add/edit/delete (admin), test connection, connect, disconnect, reconnect; each camera has its own dashboard with metrics, rule status and logs.
7. **Vehicle detections** - sampled detection records (one per tracked vehicle per interval) with filters and CSV.
8. **Tracking & counting** - unique tracks, per-line in/out, lane-wise counts by vehicle type.
9. **ANPR** - plate crops, normalised registration, OCR text, confidence, format validity, search, **verify / correct / reject**; click a plate for its history (sightings + violations).
10. **Violations** - filter by status/type/camera/plate; open an event to see the evidence image, details and notes; admins confirm or dismiss. Events are *candidates* until confirmed.
11. **Evidence gallery** - all stored plate crops and violation images, with preview.
12. **Analytics & reports** - hourly/daily/weekly/monthly traffic, lane-wise, density heat map (hour x weekday), violation categories, camera table; downloads: PDF summary and CSV (summary, detections, tracks, counts, plates, violations).
13. **User management** (admin).
14. **System settings** (admin) - default confidence, frame stride, max width, record interval, max live cameras, FPS cap, OCR threshold; shows which AI models/libraries are ready.
Also: **System logs** (admin) and the bell icon (pending-violation count + pop-up for new events).

## Camera configuration (JSON)
Coordinates are normalised 0-1 (x right, y down). See `sample_config/`.
```json
{
  "counting_lines": [{"name": "main", "points": [[0.05,0.6],[0.95,0.6]], "invert": false}],
  "lanes": [{"name": "Lane 1", "polygon": [[0.05,0.3],[0.5,0.3],[0.5,1],[0.05,1]]}],
  "confidence": 0.35, "frame_stride": 1, "max_frame_width": 960, "count_reference": "bottom",
  "anpr": {"enabled": true, "max_attempts_per_track": 6, "min_vehicle_area_frac": 0.01},
  "violations": { "...": "see below" }
}
```
* **Counting direction**: for a line drawn left to right, *in* = moving down the image (towards the camera). Set `"invert": true` to swap. Each tracked vehicle is counted at most once per line.
* **red_light**: `{"enabled":true,"stop_line":[[..],[..]],"direction":"any|in|out","signal":{"mode":"external|manual|cycle|timeline", ...}}`
  * `external`/`manual`: state pushed via `POST /api/cameras/<id>/signal/` body `{"state":"red"}` (header `X-API-Key: <SIGNAL_API_KEY>` or a logged-in session). Until a state is received the state is *unknown* and nothing is flagged.
  * `cycle`: `{"red_s":30,"yellow_s":3,"green_s":30,"offset_s":0}`; `timeline`: `[[start_s,end_s,"red"],...]` in video seconds.
* **wrong_way**: `{"enabled":true,"allowed_vector":[0,1],"confirm_frames":5,"min_displacement_frac":0.06,"angle_threshold_deg":120}`
* **restricted_zone**: `{"enabled":true,"polygon":[...],"vehicle_types":["truck"],"min_frames":8}`
* **overspeed**: `{"enabled":true,"mode":"gates","limit_kmh":40,"tolerance_kmh":3,"gates":{"line_a":[...],"line_b":[...],"distance_m":12}}`; `homography` needs `image_points` (4, normalised) + `world_points_m` (4, metres on the road plane); `external` needs `trigger_line` and radar readings via `POST /api/cameras/<id>/speed/ {"speed_kmh": 72}`.
* **helmet / seatbelt**: `{"enabled":true,"model_path":"models/helmet_model.pt","violation_classes":["no_helmet"],"conf":0.45,"confirm_hits":3}`
Invalid or incomplete configurations are rejected on save with an explanation; rules whose prerequisites are missing are shown as *disabled* with the reason.

## Human verification workflow
New events have status **Needs review**. An administrator opens the evidence, adds a note, and **Confirms** or **Dismisses**; the reviewer and time are recorded. Plate text can be corrected by any user; corrections propagate to the vehicle track and to violations without a plate.

## Data & privacy
Plates and images are personal data in many jurisdictions. Restrict access (roles), define retention, and follow local law before using the system for enforcement. This project is an engineering/education prototype, not a certified enforcement system.
