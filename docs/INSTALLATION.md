# Installation (Windows 10/11)

## 1. Prerequisites
* **Python 3.10 - 3.12** (64-bit) from python.org - tick *Add python.exe to PATH*.
* Optional: **FFmpeg** on PATH (converts annotated videos to browser-playable H.264).
* Optional: **Redis** for Celery (Memurai, WSL Redis or Docker) - only if you set `USE_CELERY=1`.
* Optional: NVIDIA GPU + CUDA drivers for faster YOLO.
* A modern browser. The UI loads Bootstrap, Font Awesome and Chart.js from CDNs (internet needed on first load; see *Offline use*).

## 2. Install
```bat
cd SmartTrafficAI
python -m venv venv
venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```
**PyTorch (installed with ultralytics).** The default wheel is CPU-only. For an NVIDIA GPU install the CUDA build first, e.g.
`pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121`, then `pip install ultralytics` (choose the command shown at pytorch.org for your CUDA version).

## 3. Configure
```bat
copy .env.example .env
notepad .env
```
Set at least `DJANGO_SECRET_KEY`. Model paths are covered in [AI_MODEL_SETUP.md](AI_MODEL_SETUP.md).

## 4. Database, admin account, run
```bat
python manage.py makemigrations traffic
python manage.py migrate
python manage.py createsuperuser
python verify_setup.py
python manage.py runserver --noreload
```
* `makemigrations` is a safety step: a ready-made `0001_initial.py` is included, so it normally reports *No changes detected*.
  If it generates an extra migration, that is fine - just run `migrate`.
* Use `--noreload` so live camera threads are not restarted by the auto-reloader.
* Optional demo accounts + example camera records (no fake detections): `python manage.py seed_demo`.

## 5. Optional: Celery + Redis (background video processing)
1. Start Redis (e.g. Memurai service). 2. In `.env`: `USE_CELERY=1`. 3. In a second terminal: `run_worker.bat`
(= `celery -A smarttraffic worker -l info --pool=solo`; `--pool=solo` is required on Windows).
Without Celery the app processes uploads in a background thread (fine for a single user/demo).

## 6. Optional: PostgreSQL (recommended for several simultaneous cameras)
Install PostgreSQL, create a database, `pip install "psycopg[binary]"`, set `DB_ENGINE=postgres` and `POSTGRES_*` in `.env`, then `migrate`.
SQLite works but live cameras write continuously; WAL mode is enabled automatically.

## 7. Production-style serving (optional)
`pip install waitress` then `waitress-serve --threads=16 --listen=0.0.0.0:8000 smarttraffic.wsgi:application`
(MJPEG streams occupy one thread per viewer). Set `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS`, a strong secret key, and serve `/media/` and static files via a reverse proxy.

## Offline use
Download the Bootstrap 5.3, Font Awesome 6 and Chart.js 4 files into `static/vendor/` and change the three CDN URLs in `templates/base.html`.

## Troubleshooting
| Symptom | Fix |
|---|---|
| `pip install` fails building a package | Upgrade pip; use Python 3.11/3.12 (64-bit); install *Microsoft C++ Build Tools* only if a wheel is unavailable |
| `ImportError: DLL load failed` (torch/cv2) | Install *Microsoft Visual C++ Redistributable 2015-2022*; make sure only **one** of opencv-python / opencv-python-headless is installed |
| `ModuleNotFoundError: celery` | `pip install celery redis` or keep `USE_CELERY=0` and ignore |
| Vehicle detection says *AI model unavailable* | See `python manage.py check_ai_setup`; install ultralytics; fix `TRAFFIC_MODEL_PATH`; the first run of a bare name like `yolov8n.pt` needs internet |
| Webcam not found / black | Close other apps using the camera; try index 1; Windows *Settings > Privacy > Camera* must allow desktop apps |
| RTSP connects in VLC but not here | Try the sub-stream path, check credentials URL-encoding, firewall; see CCTV_SETUP.md |
| Annotated video will not play in browser | Install FFmpeg (auto-converts) or download the file and open it with VLC |
| `database is locked` | Use PostgreSQL, or lower `MAX_LIVE_CAMERAS`; SQLite WAL is already on |
| Live feed freezes after code change | You ran without `--noreload`; restart with it |
| `makemigrations --check` reports drift | Run `python manage.py makemigrations traffic` then `migrate` |
