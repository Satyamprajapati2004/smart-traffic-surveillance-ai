# VERIFICATION - what was and was not tested

Verification date: 2026-12-06, in an isolated Linux sandbox with Python 3.12, OpenCV 5, NumPy, SciPy, ReportLab and
`cryptography` available, **but without Django, PyTorch, Ultralytics, EasyOCR, Celery/Redis, internet, GPU, webcam or
camera hardware, and without any model weights.** Statuses below are literal.

Legend: **TESTED** = executed and passed here. **COMPILE-CHECKED** = syntax/static checks only, never executed.
**REQUIRES YOUR MACHINE** = cannot be validated without the missing dependency/hardware; run the listed command.

## 1. TESTED (executed here, all passing)
Command: `python -m unittest discover -s tests_core -t .` -> **Ran 50 tests ... OK**

| Area | Evidence |
|---|---|
| Geometry (segment/line crossing, polygon, IoU, homography metric accuracy) | `test_geometry_tracker_counting.py` |
| IoU tracker: stable unique IDs, noise suppression, short-occlusion survival | same |
| Counting lines: in/out direction, **no double counting** under jitter, lane assignment, invert, missing history | same |
| Bug found & fixed by these tests: vehicle landing exactly on a counting line was missed (`crosses_segment`) | `test_pipeline_e2e.py` |
| Indian plate parsing: valid formats, BH series, OCR-confusion correction with limits, invalid text rejected, never guessed | `test_anpr.py` |
| Plate recognizer logic with **injected test doubles** (fake detector/OCR); unavailable-without-model behaviour | `test_anpr.py` |
| Violation rules: red light (timeline/manual/cycle signal, unknown state -> no claim, once per track), wrong way, restricted zone + type filter, over-speed gates / homography / external reading, rules refuse to run without prerequisites | `test_violations_config.py` |
| Config validation + merging | same |
| **End-to-end video pipeline** on a synthetic video (OpenCV decode -> detect -> track -> count -> lanes -> rules -> evidence JPEG -> annotated MP4 written and re-read): counts in/out = 1/1, 2 unique IDs, lane split, frame stride, cancel, red-light on/off, restricted zone, wrong way, disabled-rule reporting | `test_pipeline_e2e.py` |
| Error handling: corrupt video, missing file, missing model -> clear errors | same |
| URL credential masking/splitting/scrubbing (password and token never in output) | `test_capture_live.py` |
| **Automatic reconnect** after stream drop (simulated by a short file hitting EOF) | same |
| Unreachable RTSP endpoint: fails cleanly after retries, secret not leaked | same |
| Live worker: processes frames, produces JPEG, reports FPS/latency, enforces simultaneous-camera limit, stops cleanly | same |
| PDF builder (ReportLab) produces a valid PDF | run directly |
| `tools/static_checks.py`: all Python compiles; 49 URL names/args used in 25 templates exist; tag balance; custom-filter loads; CSRF tokens in all POST forms | passes |
| Benchmark harness runs (plumbing only, motion detector: ~180-260 FPS on 640x360, ~4 ms/frame, ~110 MB) | executed; **this is not a YOLO benchmark** |
| `verify_setup.py` runs and reports honestly (FAILs here are exactly the missing Django install) | executed |

Important limits of these tests: they use the **diagnostic motion detector on synthetic rectangles**. They prove the
tracking/counting/rule/evidence/persistence plumbing, **not** YOLO detection accuracy, plate-recognition accuracy or
real-world robustness.

## 2. COMPILE-CHECKED ONLY (written, never executed here)
* All Django code: settings, models, forms, views, services (`persistence`, `jobs`, `live_service`, `analytics`, `reports`), API, admin, management commands, Celery task, signals.
* `traffic/migrations/0001_initial.py` - **generated programmatically from `models.py`** with a recording stub of `django.db.models` so the two cannot drift, but it has **never been run by Django**. `makemigrations --check` in `verify_setup.py` will tell you if anything differs; the install steps run `makemigrations` anyway (it simply reports "No changes" if all is well).
* All 25 templates: tag-balanced and URL-checked statically; **never rendered by Django or a browser**.
* The Django test suite (`traffic/tests/`, ~45 tests): written, compile-checked, **not executed**. Expect to fix small issues on first run; please report them.
* `static/js/app.js` and the inline page scripts (Chart.js, polling, MJPEG tiles): not run in a browser.

## 3. REQUIRES YOUR MACHINE (cannot be validated here)
| Feature | How to verify | Needs |
|---|---|---|
| Django system check, migrations, server start | `python verify_setup.py` | `pip install -r requirements.txt` |
| Django test suite | `python manage.py test traffic` or `run_tests.bat` | Django |
| YOLO detection + ByteTrack inference | `verify_setup.py` (YOLO line), upload a video | ultralytics + weights |
| Detection / counting accuracy | TESTING_GUIDE section 3 | your test footage |
| ANPR end-to-end (plate model + EasyOCR/PaddleOCR) | upload a clip with visible plates | plate model weights + OCR |
| Helmet / seat-belt violations | enable rule, run clip | specialised trained models |
| Over-speed accuracy | compare with a reference speed | surveyed calibration or radar |
| Red-light in production | integrate signal controller via API | signal-state feed |
| Webcam capture on Windows (DirectShow) | `verify_setup.py --webcam`, Webcam page | webcam |
| Real RTSP CCTV, reconnect with a physical camera | `verify_setup.py --rtsp ...`, CCTV page | camera/RTSP server |
| Multi-camera performance, CPU/GPU numbers | `manage.py benchmark`, camera pages | your hardware |
| Celery + Redis background jobs | `USE_CELERY=1`, `run_worker.bat` | Redis/Memurai |
| H.264 conversion for in-browser playback | process a video | FFmpeg on PATH |
| UI rendering, responsiveness, charts | open each page, resize window | browser + internet for CDNs |
| PostgreSQL mode | `DB_ENGINE=postgres` | PostgreSQL |

## 4. Known limitations (design, not bugs)
* The project ships no weights; ANPR, helmet, seat-belt and speed features are unavailable until configured.
* Tracker state is per model instance, so each live camera loads its own YOLO instance (memory per camera).
* `runserver` serves MJPEG with one thread per viewer; use `--noreload`.
* Thread-based jobs do not survive a server restart (they are marked *interrupted*; use Celery for durability).
* Wall-clock times of uploaded videos default to the processing time unless you enter the recording start time.
* Speed values are estimates and every violation is a *candidate* requiring human confirmation.

## 5. Reporting results
After running on your machine, update the tables in `docs/PROJECT_REPORT.md` (section 8) with the numbers you measured.
