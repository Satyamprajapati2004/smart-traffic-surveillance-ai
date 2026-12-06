# AI-Based Smart Traffic Surveillance & Violation Detection System

## Project Overview

This project is an end-to-end **AI-based traffic surveillance and violation detection system** built with **Python, OpenCV, YOLO (Ultralytics) and Django**.

It processes traffic video from **uploaded files, a laptop/USB webcam and RTSP CCTV cameras**, then detects and tracks vehicles, counts them across virtual lines, reads Indian number plates, and raises evidence-backed violation events that an administrator reviews. Everything is stored in a relational database and shown in a responsive **Smart Traffic Command Center** dashboard with Chart.js analytics and downloadable reports.

The solution provides insights into:

* Vehicle detection and classification (car, motorcycle, bus, truck, bicycle)
* Unique vehicle tracking and in/out counting
* Lane-wise and camera-wise traffic statistics
* Number plate recognition (ANPR) for Indian plates
* Traffic violation events with evidence images
* Hourly, daily, weekly and monthly traffic trends
* Traffic density by hour and weekday

---

## Project Objectives

* Detect road vehicles in video using YOLO
* Track vehicles with persistent IDs (ByteTrack) and avoid double counting
* Count vehicles with configurable virtual lines and lane polygons
* Detect and read Indian number plates (plate detector + OCR + format validation)
* Detect configurable violations and store evidence
* Provide a human verification workflow (confirm / dismiss)
* Support three testing modes: video upload, live webcam and live CCTV (RTSP)
* Build a professional analytics dashboard with CSV and PDF reports
* Provide role-based access (administrator and operator)

---

## Project Architecture

```text
        Video File  |  Webcam  |  RTSP CCTV Camera
                          │
                          ▼
                 ┌─────────────────┐
                 │  Frame Capture  │  (latest-frame reader,
                 │  + Reconnect    │   auto-reconnect)
                 └────────┬────────┘
                          ▼
                 ┌─────────────────┐
                 │ YOLO Detection  │
                 │ + ByteTrack     │
                 └────────┬────────┘
                          ▼
        ┌─────────────────┼──────────────────┐
        ▼                 ▼                  ▼
  Line / Lane         ANPR              Violation Rules
  Counting     (plate model + OCR)   (red light, wrong way,
                                      zone, speed, helmet,
                                      seat belt)
        └─────────────────┼──────────────────┘
                          ▼
                Evidence + Annotated Frame
                          │
                          ▼
             ┌─────────────────────────┐
             │ Django + Relational DB  │
             └────────────┬────────────┘
                          ▼
             Dashboard · Review · Reports
```

---

## Technology Stack

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-092E20?style=for-the-badge&logo=django&logoColor=white)
![OpenCV](https://img.shields.io/badge/OpenCV-5C3EE8?style=for-the-badge&logo=opencv&logoColor=white)
![YOLO](https://img.shields.io/badge/YOLO-Ultralytics-00FFFF?style=for-the-badge)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?style=for-the-badge&logo=pytorch&logoColor=white)
![Bootstrap](https://img.shields.io/badge/Bootstrap-7952B3?style=for-the-badge&logo=bootstrap&logoColor=white)
![Chart.js](https://img.shields.io/badge/Chart.js-FF6384?style=for-the-badge&logo=chartdotjs&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![Celery](https://img.shields.io/badge/Celery-37814A?style=for-the-badge&logo=celery&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-DC382D?style=for-the-badge&logo=redis&logoColor=white)
![Git](https://img.shields.io/badge/Git-F05032?style=for-the-badge&logo=git&logoColor=white)
![GitHub](https://img.shields.io/badge/GitHub-181717?style=for-the-badge&logo=github&logoColor=white)

---

## Project Structure

```text
SmartTrafficAI/
│
├── smarttraffic/            # Django project (settings, urls, celery)
├── traffic/
│   ├── pipeline/            # AI pipeline (capture, detector, tracker, counting, anpr, violations, live)
│   ├── services/            # Persistence, jobs, live cameras, analytics, reports
│   ├── views/               # Pages and JSON API
│   ├── models.py            # 13 database models
│   └── tests/               # Django tests
│
├── templates/               # Bootstrap 5 UI (14 pages)
├── static/                  # CSS and JavaScript
├── tests_core/              # Tests that do not need Django
├── tools/                   # Static checks, migration generator
├── sample_config/           # Example camera configurations
├── models/                  # Put model weights here (not included)
├── docs/                    # Full documentation
│
├── verify_setup.py          # Environment and project verification
├── requirements.txt
├── .env.example
├── VERIFICATION.md          # What was tested and what was not
└── README.md
```

---

## Project Workflow

```text
Video / Webcam / RTSP
        │
        ▼
Vehicle Detection (YOLO)
        │
        ▼
Tracking (ByteTrack)
        │
        ▼
Counting Lines & Lanes
        │
        ▼
ANPR (plate detection + OCR)
        │
        ▼
Violation Rule Evaluation
        │
        ▼
Evidence + Database Storage
        │
        ▼
Human Review & Analytics Dashboard
```

### 1. Vehicle Detection

YOLOv8 (Ultralytics) detects cars, motorcycles, buses, trucks and bicycles. Bounding boxes, class names and confidence scores are shown on the annotated video. The confidence threshold is configurable.

### 2. Tracking and Counting

ByteTrack assigns a unique ID to each vehicle. A vehicle is counted at most once per line, with separate **in** and **out** counts and lane-wise counts. Lines and lanes are configured per camera.

### 3. Number Plate Recognition (ANPR)

A dedicated plate-detection model finds the plate, EasyOCR or PaddleOCR reads it, and the text is normalised and validated against Indian registration formats (including the BH series). Common OCR confusions such as O/0 and I/1 are corrected position by position. Every plate can be verified, corrected or rejected by a person, and each plate has a searchable history.

### 4. Violation Detection

| Violation | What it needs |
|---|---|
| Red-light jumping | Stop line and a signal-state source (API, timing or timeline) |
| Wrong-way driving | Legal direction of travel |
| Restricted-zone entry | Zone polygon |
| Over-speeding | Speed calibration (homography or two measured gates) or external radar input |
| No helmet | A trained helmet model |
| No seat belt | A trained seat-belt model |

Each rule refuses to run without its prerequisites and the dashboard shows the reason. For every event the system stores an evidence image, timestamp, camera, tracking ID, plate (when available), type and confidence. An administrator then confirms or dismisses it.

### 5. Three Testing Modes

* **Video upload:** upload MP4, AVI, MOV, MKV and more. Processing runs in the background, with progress, an annotated video, counts and a PDF report.
* **Live webcam:** choose a camera, start and stop processing, and watch live FPS, latency and counters.
* **Live CCTV / IP camera (RTSP):** multiple cameras, encrypted credentials, connect / disconnect / reconnect, automatic reconnection and a per-camera dashboard.

---

# Dashboard Pages

1. Login and authentication
2. Main dashboard
3. Live surveillance
4. Video upload and processing
5. Webcam monitoring
6. CCTV / IP camera management
7. Vehicle detection records
8. Vehicle tracking and counting
9. ANPR management
10. Traffic violation management
11. Evidence gallery
12. Analytics and reports
13. User management
14. System settings

## Dashboard KPIs

* Total sampled vehicle detections
* Unique vehicles tracked
* Line crossings (in / out)
* Plates recognised
* Violation events and events awaiting review
* Per-type counts (car, motorcycle, bus, truck, bicycle)

## Dashboard Visualizations

* Hourly, daily, weekly and monthly traffic
* Vehicle mix
* Lane-wise crossings
* Camera-wise statistics
* Violation categories
* Traffic density heat map (hour of day × weekday)
* Downloadable **CSV** and **PDF** reports

---

# Dashboard Preview

![Dashboard](images/dashboard.png)

> Add your dashboard screenshot as `images/dashboard.png` for the GitHub preview.

---

# Installation & Setup (Windows)

## Requirements

* Python 3.10 – 3.12 (3.11 recommended)
* Git
* Optional: FFmpeg (browser-playable annotated videos)
* Optional: Redis or Memurai (only for Celery background jobs)
* Optional: NVIDIA GPU with CUDA (faster detection)

## Step 1 — Clone the repository

```bash
git clone https://github.com/Satyamprajapati2004/smart-traffic-surveillance-ai.git
cd smart-traffic-surveillance-ai
```

> If you downloaded the ZIP instead, open the inner `SmartTrafficAI` folder, the one that contains `manage.py`.

## Step 2 — Create the virtual environment and install packages

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

## Step 3 — Configure

```bash
copy .env.example .env
```

Edit `.env` and set at least `DJANGO_SECRET_KEY`. Model paths are described in `docs/AI_MODEL_SETUP.md`.

## Step 4 — Initialise the database and create an admin

```bash
python manage.py makemigrations traffic
python manage.py migrate
python manage.py createsuperuser
```

## Step 5 — Verify the setup

```bash
python verify_setup.py
```

## Step 6 — Run the application

```bash
python manage.py runserver --noreload
```

Open **http://127.0.0.1:8000/** and log in with the admin account. Use `--noreload` so live camera threads are not restarted by the auto-reloader.

---

# AI Model Setup

No model weights are bundled. Each AI feature switches on only when its model is present.

| Feature | Model | Setting in `.env` |
|---|---|---|
| Vehicle detection | YOLOv8 weights (auto-downloaded on first run) | `TRAFFIC_MODEL_PATH` |
| Number plate detection | A YOLO plate-detector model | `PLATE_MODEL_PATH` |
| OCR | EasyOCR (default) or PaddleOCR | `OCR_ENGINE` |
| Helmet violation | A trained helmet model | `HELMET_MODEL_PATH` |
| Seat-belt violation | A trained seat-belt model | `SEATBELT_MODEL_PATH` |

Check what is ready with:

```bash
python manage.py check_ai_setup
```

Full instructions: [`docs/AI_MODEL_SETUP.md`](docs/AI_MODEL_SETUP.md)

---

# Background Processing (Optional)

By default uploaded videos are processed in a background thread. For Celery and Redis:

```bash
# .env
USE_CELERY=1

# second terminal
celery -A smarttraffic worker -l info --pool=solo
```

`--pool=solo` is required on Windows.

---

# Testing

```bash
# Tests that do not need Django (AI pipeline)
python -m unittest discover -s tests_core -t .

# Django tests
python manage.py test traffic

# Static checks
python tools/static_checks.py

# Performance benchmark
python manage.py benchmark path\to\video.mp4 --frames 300
```

The exact status of every feature (tested, compile-checked only, or needing your machine) is recorded in [`VERIFICATION.md`](VERIFICATION.md).

---

# Documentation

| Document | Description |
|---|---|
| [`docs/INSTALLATION.md`](docs/INSTALLATION.md) | Windows installation and troubleshooting |
| [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) | Using every page and camera configuration |
| [`docs/TESTING_GUIDE.md`](docs/TESTING_GUIDE.md) | Test checklist and accuracy measurement |
| [`docs/AI_MODEL_SETUP.md`](docs/AI_MODEL_SETUP.md) | Adding YOLO and plate model weights |
| [`docs/CCTV_SETUP.md`](docs/CCTV_SETUP.md) | RTSP camera setup |
| [`docs/DATABASE_SCHEMA.md`](docs/DATABASE_SCHEMA.md) | Database tables and relationships |
| [`docs/PROJECT_REPORT.md`](docs/PROJECT_REPORT.md) | Project report |
| [`VERIFICATION.md`](VERIFICATION.md) | What was verified and what was not |

---

# Key Features

* YOLO vehicle detection with ByteTrack tracking
* Configurable counting lines, lanes and in/out counting without double counting
* Indian number plate recognition with format validation and manual correction
* Six configurable violation rules with evidence images
* Human verification workflow for every violation
* Video upload, live webcam and live RTSP CCTV modes
* Automatic reconnection for camera streams
* Camera passwords stored encrypted and never shown in pages or logs
* Role-based access for administrators and operators
* Chart.js analytics with CSV and PDF reports
* Celery and Redis support for background processing
* Responsive dark navy Bootstrap 5 interface

---

# Honest Limitations

* The project does not include model weights. Plate reading, helmet, seat-belt and speed features stay disabled until their models or calibration are configured.
* Red-light detection never guesses the signal. It needs a signal-state source.
* Speed values are estimates that depend on calibration.
* All violations are candidates until a person confirms them.
* Accuracy depends on the model and the footage. Measure it on your own videos and record the numbers in `docs/PROJECT_REPORT.md`.
* Plate images are personal data. Follow local law and set access and retention rules before real use.

---

# Future Enhancements

* Traffic-light state detection from video
* Vehicle re-identification across cameras
* ONVIF camera discovery
* Mobile and email alerts
* Docker deployment with HTTPS
* Additional trackers (BoT-SORT, DeepSORT)
* GPU batching for many cameras

---

# Project Summary

**Project Name:** AI-Based Smart Traffic Surveillance & Violation Detection System

**Project Type:** Computer Vision · Traffic Analytics · Web Application

**Primary Tools:** Python, OpenCV, YOLO (Ultralytics), ByteTrack, EasyOCR, Django, Chart.js

**Key Deliverable:** A working traffic command center with detection, tracking, ANPR, violations and analytics

---

# Skills Demonstrated

* Computer Vision
* Object Detection and Tracking
* OCR and ANPR
* Python
* Django Full-Stack Development
* Relational Database Design
* REST-style APIs
* Background Processing (Celery, Redis)
* Data Visualization (Chart.js)
* Software Testing
* Git & GitHub

---

## Author

**Satyam Prajapati**
GitHub: [@Satyamprajapati2004](https://github.com/Satyamprajapati2004)

---

## License

This project is intended for educational, portfolio, and demonstration purposes. It is not a certified enforcement system.
