"""Frame sources: video files, USB/laptop webcams and RTSP/IP cameras with automatic reconnection."""
from __future__ import annotations

import logging
import os
import platform
import re
import threading
import time
from typing import Any, List, Optional, Tuple
from urllib.parse import quote, urlsplit, urlunsplit

log = logging.getLogger("traffic.capture")

# TCP transport + 5 s socket timeout make RTSP failures surface quickly instead of hanging.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;5000000")


class SourceError(RuntimeError):
    pass


def mask_url(url: str) -> str:
    """Return a log/UI-safe form of a stream URL: no credentials, no query string."""
    try:
        s = urlsplit(url)
        host = s.hostname or ""
        if s.port:
            host += f":{s.port}"
        return urlunsplit((s.scheme, host, s.path, "", ""))
    except Exception:
        return "<unparseable url>"


def scrub(text: str, secrets: Tuple[str, ...] = ()) -> str:
    """Remove URLs/credentials from an error message."""
    text = re.sub(r"rtsp[s]?://\S+", "<stream-url>", str(text), flags=re.I)
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return text


def inject_credentials(url: str, username: str = "", password: str = "") -> str:
    if not username:
        return url
    s = urlsplit(url)
    host = s.hostname or ""
    if s.port:
        host += f":{s.port}"
    cred = quote(username, safe="") + (":" + quote(password, safe="") if password else "")
    return urlunsplit((s.scheme, f"{cred}@{host}", s.path, s.query, ""))


def split_credentials(url: str) -> Tuple[str, str, str]:
    """'rtsp://user:pw@host/p' -> ('rtsp://host/p', 'user', 'pw')."""
    from urllib.parse import unquote
    s = urlsplit(url)
    user, pw = unquote(s.username or ""), unquote(s.password or "")
    host = s.hostname or ""
    if s.port:
        host += f":{s.port}"
    return urlunsplit((s.scheme, host, s.path, s.query, "")), user, pw


def _open_capture(target, backend: Optional[int] = None):
    import cv2
    return cv2.VideoCapture(target, backend) if backend is not None else cv2.VideoCapture(target)


def list_webcams(max_index: int = 5) -> List[dict]:
    """Probe local camera indexes (server-side). Returns [{index, width, height, working}]."""
    import cv2
    backend = cv2.CAP_DSHOW if platform.system() == "Windows" else None
    out = []
    for i in range(max_index):
        cap = _open_capture(i, backend)
        ok = bool(cap.isOpened())
        info = {"index": i, "working": False, "width": 0, "height": 0}
        if ok:
            good, frame = cap.read()
            if good and frame is not None:
                info.update(working=True, width=int(frame.shape[1]), height=int(frame.shape[0]))
        cap.release()
        if info["working"]:
            out.append(info)
    return out


class ThreadedCapture:
    """Reads a camera in a background thread, keeps only the newest frame, and reconnects on failure.

    status: idle | connecting | connected | reconnecting | failed | stopped
    max_retries=0 means retry forever. Credentials never appear in last_error or logs.
    """

    def __init__(self, target: Any, name: str = "camera", kind: str = "rtsp", backend: Optional[int] = None,
                 max_retries: int = 0, backoff: Tuple[float, ...] = (1, 2, 4, 8, 15, 30), read_fail_limit: int = 25,
                 secrets: Tuple[str, ...] = ()):
        self._target, self.name, self.kind, self._backend = target, name, kind, backend
        self.max_retries, self.backoff, self.read_fail_limit, self._secrets = max_retries, backoff, read_fail_limit, secrets
        self.status = "idle"
        self.last_error = ""
        self.attempts = 0
        self.reconnects = 0
        self.frames = 0
        self.size = (0, 0)
        self._frame = None
        self._frame_id = 0
        self._cond = threading.Condition()
        self._stop = threading.Event()
        self._force = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._was_connected = False

    def start(self) -> "ThreadedCapture":
        if self._thread and self._thread.is_alive():
            return self
        self._stop.clear()
        self.status = "connecting"
        self._thread = threading.Thread(target=self._run, name=f"capture-{self.name}", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        if self._thread:
            self._thread.join(timeout=8)
        self.status = "stopped"

    def reconnect(self) -> None:
        """Force the reader to drop the current connection and reconnect now."""
        self._force.set()

    def read(self, last_id: int = 0, timeout: float = 1.0) -> Tuple[bool, Any, int]:
        with self._cond:
            if self._frame_id == last_id and not self._stop.is_set():
                self._cond.wait(timeout)
            if self._frame is None or self._frame_id == last_id:
                return False, None, last_id
            return True, self._frame, self._frame_id

    def _fail(self, msg: str) -> None:
        self.last_error = scrub(msg, self._secrets)
        log.warning("[%s] %s", self.name, self.last_error)

    def _run(self) -> None:
        cap = None
        fails = 0
        consecutive_open_failures = 0
        while not self._stop.is_set():
            if cap is None:
                self.attempts += 1
                self.status = "reconnecting" if self._was_connected or consecutive_open_failures else "connecting"
                try:
                    cap = _open_capture(self._target, self._backend)
                    if not cap.isOpened():
                        raise SourceError("could not open the stream/device")
                except Exception as exc:
                    if cap is not None:
                        cap.release()
                    cap = None
                    consecutive_open_failures += 1
                    self._fail(f"open failed: {exc}")
                    if self.max_retries and consecutive_open_failures > self.max_retries:
                        self.status = "failed"
                        return
                    delay = self.backoff[min(consecutive_open_failures - 1, len(self.backoff) - 1)]
                    self._stop.wait(delay)
                    continue
                if self._was_connected:
                    self.reconnects += 1
                self._was_connected = True
                consecutive_open_failures = 0
                fails = 0
                self.status = "connected"
                self.last_error = ""
            if self._force.is_set():
                self._force.clear()
                cap.release()
                cap = None
                continue
            ok, frame = cap.read()
            if not ok or frame is None:
                fails += 1
                if fails >= self.read_fail_limit or self.kind == "file":
                    self._fail("stream interrupted; reconnecting")
                    cap.release()
                    cap = None
                    consecutive_open_failures = 1  # triggers 'reconnecting' + backoff next loop
                    self.status = "reconnecting"
                    self._stop.wait(self.backoff[0])
                    consecutive_open_failures = 0
                else:
                    time.sleep(0.02)
                continue
            fails = 0
            with self._cond:
                self._frame = frame
                self._frame_id += 1
                self.frames += 1
                self.size = (frame.shape[1], frame.shape[0])
                self._cond.notify_all()
        if cap is not None:
            cap.release()
        self.status = "stopped"


def make_webcam(index: int, width: int = 0, height: int = 0, name: str = "webcam") -> ThreadedCapture:
    import cv2
    backend = cv2.CAP_DSHOW if platform.system() == "Windows" else None
    cap = ThreadedCapture(index, name=name, kind="webcam", backend=backend, max_retries=5, backoff=(1, 2, 3))
    return cap


def make_rtsp(url: str, name: str, max_retries: int = 0, secrets: Tuple[str, ...] = ()) -> ThreadedCapture:
    import cv2
    return ThreadedCapture(url, name=name, kind="rtsp", backend=cv2.CAP_FFMPEG, max_retries=max_retries, secrets=secrets)


def test_connection(target: Any, kind: str = "rtsp", timeout: float = 12.0, secrets: Tuple[str, ...] = ()) -> dict:
    """One-shot connectivity check: open the source and read a frame. Never raises, never leaks credentials."""
    import cv2
    result = {"ok": False, "message": "", "width": 0, "height": 0, "elapsed_ms": 0}

    def work():
        t0 = time.perf_counter()
        try:
            backend = cv2.CAP_FFMPEG if kind == "rtsp" else (cv2.CAP_DSHOW if platform.system() == "Windows" else None)
            cap = _open_capture(target, backend)
            if not cap.isOpened():
                result["message"] = "Could not open the stream/device (check URL, credentials, network and camera power)."
                return
            for _ in range(30):
                ok, frame = cap.read()
                if ok and frame is not None:
                    result.update(ok=True, message="Connected and received video.", width=int(frame.shape[1]),
                                  height=int(frame.shape[0]))
                    break
            else:
                result["message"] = "Connected but no frames were received (wrong stream path or codec?)."
            cap.release()
        except Exception as exc:
            result["message"] = scrub(f"Connection error: {exc}", secrets)
        finally:
            result["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)

    th = threading.Thread(target=work, daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        result["message"] = f"Timed out after {timeout:.0f}s waiting for the camera."
    return result
