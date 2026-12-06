# AI model setup

The application ships **no model weights**. Each AI feature switches on only when its model is present.
Run `python manage.py check_ai_setup` (or open *System settings*) to see what is ready.

## 1. Vehicle detection + tracking (required)
* Library: `pip install ultralytics`.
* Weights: any Ultralytics YOLO detection model trained on COCO works (classes car, motorcycle, bus, truck, bicycle are used; `person` is ignored).
  * Easiest: leave `TRAFFIC_MODEL_PATH=yolov8n.pt` - Ultralytics downloads it on first use (internet needed once).
  * Offline: download the weights file on another machine and place it at `models/yolov8n.pt`, set `TRAFFIC_MODEL_PATH=models/yolov8n.pt`.
  * Larger models (`yolov8s/m.pt`) are more accurate and slower. GPU: `TRAFFIC_DEVICE=0`.
* Auto-rickshaws are not a COCO class. To count them, use a custom model with a class named e.g. `auto`, `autorickshaw`, `three wheeler` - these names are mapped to the type *auto* automatically.
* Tracker: `DETECTOR_BACKEND=yolo-bytetrack` (default, Ultralytics ByteTrack) or `yolo-iou` (built-in simple tracker).
* `DETECTOR_BACKEND=motion` is a **diagnostic background-subtraction detector, not AI** and not a vehicle classifier. It exists to check counting/rule plumbing without weights. Never use it for real analytics.

## 2. Number-plate detection + OCR (ANPR)
Two components are needed:
1. **A plate detector**: a YOLO model that outputs a bounding box for licence plates. Obtain/train one (e.g. train YOLOv8 on a public licence-plate dataset - check the dataset licence, and prefer images of Indian plates). Save as `models/license_plate_detector.pt` and set `PLATE_MODEL_PATH=models/license_plate_detector.pt`.
2. **An OCR engine**: `pip install easyocr` (default; downloads its English recognition model on first use - ~100 MB, internet needed once, or copy `~/.EasyOCR/model` from another machine) or PaddleOCR (`pip install -r requirements-optional.txt`, `OCR_ENGINE=paddleocr`).

How it works: for vehicles large enough in frame, the plate detector runs on the vehicle crop, the plate is upscaled + contrast-enhanced, OCR reads it, and the text is normalised to the Indian format `SS NN [AAA] NNNN` (or BH series). Common confusions (O/0, I/1, S/5, B/8, G/6, Z/2) are corrected position-wise, with a limit on how many characters may be altered; text with an invalid state code or shape is stored as *unverified format* and never reported as valid.
Repeated reads of one vehicle are voted; every record can be verified, corrected or rejected by a human.
Accuracy depends heavily on the plate model, camera resolution, angle and lighting - **measure it on your own footage** (see TESTING_GUIDE).

## 3. Helmet and seat-belt violations
No generic model can do this. You need models trained for it:
* Helmet: YOLO model run on the rider region of motorcycle tracks, with a class meaning "no helmet" (default accepted names: `no_helmet`, `without_helmet`, `no helmet` - change `violation_classes` in the camera config for your model).
* Seat belt: YOLO model run on the windscreen area of car tracks with a class such as `no_seatbelt`; needs a camera that can see into the cabin (close, high-resolution, low angle).
Set `HELMET_MODEL_PATH` / `SEATBELT_MODEL_PATH` and enable the rule on the camera. Detections need several confirmations (`confirm_hits`) before an event is raised.

## 4. Violations needing calibration or external input
| Rule | Prerequisite |
|---|---|
| Red light | Stop line + a signal-state source: `external` (your controller calls `POST /api/cameras/<id>/signal/` with header `X-API-Key`), `manual` (operator/API), `cycle` (fixed timing you configure) or `timeline` (phases you read off an uploaded video). Red light is **never inferred from the picture**. |
| Wrong way | Legal direction vector `[dx, dy]` in image coordinates |
| Restricted zone | Polygon (+ optional vehicle types) |
| Over-speed | `homography` (4 image points matched to 4 surveyed ground points in metres), `gates` (two lines + the measured real distance between them) or `external` radar readings (`POST /api/cameras/<id>/speed/`). Without calibration the rule stays disabled. Speeds are estimates; validate against a reference before any enforcement use. |

## 5. Hardware guidance
CPU-only works for demos (a few FPS with yolov8n at 640 px). For several live cameras use an NVIDIA GPU, `frame_stride` 2-3 and PostgreSQL. Each live camera loads its own model instance (needed for tracker state), so memory grows per camera - keep `MAX_LIVE_CAMERAS` modest.
