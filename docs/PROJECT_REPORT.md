# Project report - AI-Based Smart Traffic Surveillance & Violation Detection System

## 1. Abstract
Road monitoring by humans is costly and inconsistent. This project implements a web-based system that applies computer vision to
video from uploaded files, a webcam and RTSP CCTV cameras to detect and track vehicles, count them across virtual lines, read Indian
number plates, and raise evidence-backed traffic-violation candidates that a human administrator confirms or dismisses. Results are
stored in a relational database and presented in an analytics dashboard with downloadable reports.

## 2. Objectives
1. Detect and classify road vehicles in real time. 2. Track them with persistent IDs and count them without duplication.
3. Recognise Indian registration plates. 4. Detect configurable violations without making unsupported claims.
5. Provide three testing modes (upload, webcam, CCTV). 6. Provide analytics, evidence management, roles and reports.

## 3. Literature / technology background (summary)
* **YOLO** single-stage detectors (Redmon et al.; Ultralytics YOLOv8/YOLO11) - real-time object detection.
* **ByteTrack** (Zhang et al., 2022) - tracking by associating almost every detection box including low-score ones.
* **ANPR** pipelines: plate localisation (detector) + OCR (CRNN-style engines such as EasyOCR/PaddleOCR) + syntax validation.
* **Homography** for mapping image points to the road plane for speed estimation.
(Add formal citations in your institution's required format.)

## 4. System architecture
```
Sources: video file | webcam | RTSP  ->  ThreadedCapture (latest-frame reader, reconnect)
   -> TrafficPipeline: Detector(+ByteTrack) -> TrackRegistry -> LineCounter/Lanes -> PlateRecognizer(+voting)
      -> RuleEngine (red light, wrong way, zone, speed, helmet, seat belt) -> Evidence renderer -> Annotated frame
   -> EventSink (DjangoSink: batched transactions) -> Relational DB  -> Django views/API -> Bootstrap + Chart.js UI
Background: Celery+Redis task (or thread) for uploads; LiveManager threads for cameras (MJPEG streaming).
```
Key design decisions: (a) the AI pipeline is framework-independent so it is unit-testable; (b) every rule declares prerequisites and is
disabled otherwise; (c) all events are candidates with a human verification workflow; (d) camera credentials are encrypted and masked;
(e) model weights are pluggable by configuration.

## 5. Modules
Vehicle detection; tracking & counting (configurable lines, lanes, de-duplication); ANPR (Indian format validation, OCR-confusion
correction, voting, human correction); violation engine; analytics (hourly/daily/weekly/monthly, lane, camera, density); web UI
(14 pages); security & roles; background processing.

## 6. Database design
See [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) - 13 tables with indexes, a unique constraint preventing duplicate tracks per session, and hourly analytics buckets.

## 7. Implementation notes
Python 3.12, Django 5, OpenCV, Ultralytics, EasyOCR, Celery/Redis, Chart.js, Bootstrap 5. Counting uses a signed-side test with a
finite-segment check, treating on-line points consistently (a bug found by the automated tests). Speed uses median segment speeds over a track window
(homography), or distance/time between two gates. Red-light requires an external signal-state source.

## 8. Results (fill in with YOUR measurements - none are claimed here)
| Clip | Conditions | Manual count | System count | Error % |
|---|---|---|---|---|
| | | | | |

| Plate test | Plates | Exact matches | Character error rate |
|---|---|---|---|
| | | | |

| Violation type | Raised | Confirmed by reviewer | Precision |
|---|---|---|---|
| | | | |

| Hardware | Model | Resolution | FPS | p95 latency | CPU % | RAM |
|---|---|---|---|---|---|---|
| | | | | | | |

## 9. Testing summary
Automated: 50 framework-independent tests passing in the development sandbox plus a Django suite to run on the target machine; see
[../VERIFICATION.md](../VERIFICATION.md) for the exact status of every feature.

## 10. Limitations
Accuracy depends on weights and footage; no bundled plate/helmet/seat-belt models; speed needs calibration; night/rain/occlusion
reduce accuracy; a single machine bounds the number of live cameras; legal and privacy requirements apply to plate data.

## 11. Future work
Per-camera model sharing for lower memory; ONVIF discovery; signal-state inference from a dedicated traffic-light classifier;
re-identification across cameras; mobile alerts; challan integration; DeepSORT/BoT-SORT options; GPU batching; HTTPS/containerised deployment.

## 12. Conclusion
The project delivers an extensible, honest, end-to-end traffic analytics platform whose components degrade gracefully when models or
calibration are missing, with a verification record separating tested behaviour from behaviour that must be validated on target hardware.
