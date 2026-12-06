# CCTV / IP camera (RTSP) setup

## 1. Find the RTSP URL
Common patterns (check your camera's manual; use the *sub-stream* for lower load):
* Hikvision: `rtsp://IP:554/Streaming/Channels/102`
* Dahua / CP Plus: `rtsp://IP:554/cam/realmonitor?channel=1&subtype=1`
* Generic ONVIF/others: `rtsp://IP:554/stream1`
Test first in VLC (*Media > Open Network Stream*).

## 2. Add the camera (administrator)
*CCTV / IP cameras > Add camera*: name, location, type **CCTV / IP camera**, the URL (credentials may be embedded `rtsp://user:pass@IP/...` or typed in the username/password fields).
The URL is stored **without credentials**; the password is stored **encrypted** (Fernet, key derived from `DJANGO_SECRET_KEY` or `CAMERA_ENCRYPTION_KEY`) and is never rendered in pages, JSON, logs or error messages. Changing the secret key makes stored passwords unreadable - re-enter them.

## 3. Test, connect, reconnect
* **Test connection** (camera page) opens the stream and reads a frame (12 s timeout) and reports resolution/latency.
* **Connect** starts live processing; **Disconnect** stops; **Reconnect** forces the stream to reopen.
* Automatic reconnection: after a stream failure the reader retries with back-off (1, 2, 4, 8, 15, 30 s). Set `"max_retries": N` in the camera config to give up after N consecutive failed opens (0 = retry forever). The status shows *Reconnecting* and the reconnect counter increases.
* Transport is forced to TCP with a 5 s socket timeout via `OPENCV_FFMPEG_CAPTURE_OPTIONS` (override by setting that environment variable yourself).

## 4. Multiple cameras
`MAX_LIVE_CAMERAS` (and *System settings*) limits simultaneous cameras; starting one more is refused with a clear message. Each camera runs its own capture thread, tracker and model instance and writes its own detections/violations. Prefer PostgreSQL, a GPU and `frame_stride` >= 2 beyond two cameras.

## 5. Camera placement and configuration
Mount the camera fixed (no PTZ drift), looking along the road. Draw counting lines across lanes where vehicles are well separated, define lane polygons, and calibrate speed with surveyed marks. Use the live frame to read normalised coordinates (x right, y down, 0-1): a point at 60 % of the width and 40 % of the height is `[0.6, 0.4]`.

## 6. Security notes
Keep cameras on a private network/VLAN; use a dedicated read-only camera account; do not expose the Django server to the internet without HTTPS and `DJANGO_DEBUG=0`.

## 7. Testing without a real camera
You can test the connection path with any RTSP source you control, e.g. a phone app that serves RTSP, or FFmpeg + MediaMTX looping a test video:
`ffmpeg -re -stream_loop -1 -i sample.mp4 -c copy -f rtsp rtsp://127.0.0.1:8554/test` (with an RTSP server such as MediaMTX running).
