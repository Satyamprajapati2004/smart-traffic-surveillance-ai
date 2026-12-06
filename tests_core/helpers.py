"""Shared helpers for the framework-independent tests: synthetic traffic video generation."""
import os
import tempfile

import numpy as np

W, H, FPS = 640, 360, 30


def make_traffic_video(path, frames=150, vehicles=None, warmup=20):
    """Write a synthetic fixed-camera video. Each vehicle = dict(x, y0, vy, vx=0, start, w=70, h=40).

    NOTE: synthetic rectangles - used only to exercise tracking/counting/rule logic deterministically.
    """
    import cv2
    vehicles = vehicles if vehicles is not None else [
        dict(x=180, y0=-50, vy=4, start=warmup),             # moves down  -> 'in'
        dict(x=420, y0=420, vy=-3, start=warmup + 10),       # moves up    -> 'out'
    ]
    wr = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    assert wr.isOpened(), "cv2 VideoWriter(mp4v) not available"
    rng = np.random.default_rng(7)
    bg = np.full((H, W, 3), 110, np.uint8)
    bg[:, W // 2 - 2:W // 2 + 2] = (200, 200, 200)
    bg = np.clip(bg.astype(int) + rng.integers(-3, 4, bg.shape), 0, 255).astype(np.uint8)
    for f in range(frames):
        img = bg.copy()
        for v in vehicles:
            if f >= v["start"]:
                k = f - v["start"]
                x = int(v["x"] + v.get("vx", 0) * k)
                y = int(v["y0"] + v["vy"] * k)
                w, h = v.get("w", 70), v.get("h", 40)
                cv2.rectangle(img, (x, y), (x + w, y + h), (30, 60, 200), -1)
                cv2.rectangle(img, (x + 8, y + 6), (x + w - 8, y + h - 6), (200, 220, 240), -1)
        wr.write(img)
    wr.release()
    return path


def tmpdir():
    return tempfile.mkdtemp(prefix="stai_")
