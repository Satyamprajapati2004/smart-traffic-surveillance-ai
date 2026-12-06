# Testing guide

## 1. Automated tests
| Command | What it covers |
|---|---|
| `python -m unittest discover -s tests_core -t .` | **50 framework-independent tests**: geometry, IoU tracker, counting lines (direction, no double count), Indian plate parsing, recognizer (with injected test doubles), all violation rules, config validation, end-to-end video pipeline (counting, lanes, rules, evidence JPEG, annotated video, stride, cancel, corrupt/missing files), URL masking, reconnect after stream drop, unreachable-RTSP failure, live worker + capacity limit |
| `python manage.py test traffic` | **Django tests**: authentication, roles/permissions, camera forms & credential security, upload -> background job -> DB persistence -> review -> CSV/PDF/ZIP, analytics, ANPR review, sink resilience, API auth |
| `pytest` | runs both suites (needs `requirements-dev.txt`) |
| `python verify_setup.py --tests` | environment checks + both suites |
| `python tools/static_checks.py` | compile + URL/template/CSRF static checks, no Django needed |
Test doubles (fake plate detector / OCR) appear only in unit tests of the ANPR logic and are labelled as such. The pipeline tests use the *diagnostic motion detector* on a synthetic video, so they validate plumbing, **not YOLO accuracy**.

## 2. Functional test checklist (manual, on your machine)
1. **Auth** - log in as admin and operator; operator must get 403 on Users/Settings.
2. **Video upload** - upload a short traffic clip (MP4). Watch progress; check annotated video, counts, tracks, per-type numbers.
3. **Detection quality** - scrub the annotated video: boxes/classes/IDs sensible? Note misses and ID switches.
4. **Counting** - count vehicles crossing the line by eye for 1-2 minutes and compare with the in/out totals (record both numbers in your report).
5. **Webcam** - *Webcam monitoring > Detect > Start*; wave objects / use a printed toy-car video on a phone; confirm live boxes, FPS, counters; Stop.
6. **CCTV** - add a camera, *Test connection*, Connect, unplug the camera/network for 30 s and plug back: status goes *Reconnecting* then *Online*, reconnect counter increases.
7. **ANPR** - with a plate model installed, use a clip with visible plates; compare recognised text to ground truth; use *Correct* to fix errors.
8. **Violations** - configure a rule (e.g. restricted zone or timeline red light on a known clip); confirm an event, evidence image, then Confirm/Dismiss as admin.
9. **Reports** - download PDF and all CSVs from Analytics.
10. **Errors** - upload a renamed .txt (rejected), a corrupt .mp4 (job *Failed* with message), stop Redis with `USE_CELERY=1` (clear "queue unavailable" error), rename the model file (clear model message).

## 3. Measuring accuracy (do this for your report)
Pick 3-5 clips (day/night/rain if possible). For each: ground-truth vehicle count (manual), system count, error %; for ANPR: exact-match rate over N plates and character error rate; for violations: precision = confirmed / raised (the review workflow gives you this directly). Report numbers honestly with clip descriptions.

## 4. Performance testing
```bat
python manage.py benchmark path\to\clip.mp4 --frames 300 --output bench.json
python verify_setup.py --video path\to\clip.mp4
```
Outputs average FPS, latency (mean/p95/max), CPU %, peak memory, track/count totals. Live metrics (FPS, latency, CPU, RAM, reconnects) are also shown on camera pages. For multi-camera tests start N cameras (up to `MAX_LIVE_CAMERAS`) and watch each camera's FPS and the server CPU/RAM; record the maximum number of cameras sustaining your target FPS.
Camera reliability: let a camera run for hours and note *reconnects* and *attempts* counters and errors in *System logs*.

## 5. Test videos (legitimate sources)
No videos are bundled. Use clips you recorded yourself, or free-licence stock footage (search "traffic", "highway", "intersection") on sites such as Pexels, Pixabay or Mixkit - **read each clip's licence** - or public research datasets under their stated terms (e.g. UA-DETRAC for vehicles; CCPD/other plate datasets for ANPR). Prefer fixed-camera, elevated views for counting and rules.
Synthetic plumbing test video: `python -c "from tests_core.helpers import make_traffic_video as m; m('synthetic.mp4')"` (coloured rectangles - only valid with `detector_backend: motion`).

## 6. Example webcam / CCTV commands
```bat
python verify_setup.py --webcam
python verify_setup.py --rtsp "rtsp://user:pass@192.168.1.20:554/stream1"
python manage.py check_ai_setup
```
