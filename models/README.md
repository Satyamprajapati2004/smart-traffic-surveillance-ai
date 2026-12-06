# models/ - put your model weights here

| File (default name)            | Used for                 | Where to get it |
|--------------------------------|--------------------------|-----------------|
| `yolov8n.pt` (or s/m/l/x)      | Vehicle detection        | Official Ultralytics weights (auto-download on first run, or download manually) |
| `license_plate_detector.pt`    | Number-plate detection   | Train/obtain a YOLO plate model (see docs/AI_MODEL_SETUP.md) |
| `helmet_model.pt`              | Helmet violation         | Train/obtain a YOLO model with a "no helmet" class |
| `seatbelt_model.pt`            | Seat-belt violation      | Train/obtain a YOLO model with a "no seatbelt" class |

Weights are NOT included in this project (licence + size). Set the paths in `.env`.
Anything not configured stays disabled and the UI shows why - nothing is simulated.
