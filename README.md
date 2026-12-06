# SmartTraffic AI - Smart Traffic Surveillance & Violation Detection System

A Django 5 command-center application that runs a computer-vision pipeline (YOLO detection, ByteTrack tracking,
virtual-line counting, Indian ANPR, rule-based violation detection) on **uploaded videos, a laptop/USB webcam and
RTSP CCTV cameras**, stores results with evidence in a relational database, and presents them in a responsive
dark-navy dashboard with Chart.js analytics, human review workflow and CSV/PDF reports.

> **Honesty policy.** Nothing is simulated. Features that need model weights, calibration, a signal-state feed or
> special hardware are *disabled with an explanation* until configured. See [VERIFICATION.md](VERIFICATION.md) for
> exactly what has been tested, what is only compile-checked, and what you must verify on your machine.

## Quick start (Windows)
```bat
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python manage.py makemigrations traffic
python manage.py migrate
python manage.py createsuperuser
python verify_setup.py
python manage.py runserver --noreload
```
(or double-click `setup_windows.bat`, then `run_server.bat`.) Open http://127.0.0.1:8000 .
Details: [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Features
| Area | What it does |
|---|---|
| Detection | YOLOv8/YOLO11 (Ultralytics); cars, motorcycles, buses, trucks, bicycles (+ auto-rickshaw if your model has it); confidence threshold configurable |
| Tracking & counting | ByteTrack IDs (or built-in IoU tracker); configurable counting lines (in/out), lane polygons, no double counting |
| ANPR | Plate-detector model + EasyOCR/PaddleOCR; Indian format validation and OCR-confusion correction; crops/evidence stored; searchable history; manual verify / correct / reject |
| Violations | Red light, wrong way, restricted zone, over-speed (homography / speed gates / external radar), helmet, seat belt - each refuses to run without its prerequisites; evidence image; admin confirm/dismiss |
| Modes | 1) Video upload (background job) 2) Live webcam 3) RTSP CCTV (multi-camera, auto-reconnect, encrypted credentials) |
| Dashboard | KPIs, hourly/daily/weekly/monthly, lane-wise, camera-wise, density heat map, violation categories, CSV + PDF |
| Platform | Roles (admin/operator), user management, settings, system logs, notifications, Celery+Redis or thread-based jobs |

## Documentation
[INSTALLATION](docs/INSTALLATION.md) - [USER_GUIDE](docs/USER_GUIDE.md) - [TESTING_GUIDE](docs/TESTING_GUIDE.md) -
[AI_MODEL_SETUP](docs/AI_MODEL_SETUP.md) - [CCTV_SETUP](docs/CCTV_SETUP.md) - [DATABASE_SCHEMA](docs/DATABASE_SCHEMA.md) -
[PROJECT_REPORT](docs/PROJECT_REPORT.md) - [VERIFICATION](VERIFICATION.md)

## Layout
```
smarttraffic/        Django project (settings, urls, celery)
traffic/pipeline/    Framework-independent AI pipeline (capture, detector, tracker, counting, anpr, violations, live, runner)
traffic/services/    Django integration (persistence sink, jobs, live service, analytics, reports)
traffic/views/       Page + API views;  templates/  static/  Bootstrap 5 + Chart.js UI
tests_core/          Tests that need no Django (pipeline, ANPR, rules, capture/reconnect, live worker)
traffic/tests/       Django tests (auth, roles, cameras, upload workflow, review, reports, sink)
tools/static_checks.py   No-Django static verification;  verify_setup.py  environment verification
sample_config/       Example camera configurations;  models/  put weights here
```
