#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import time
import threading
from dataclasses import dataclass
from typing import Optional, Tuple, List

import cv2
import mediapipe as mp
from pythonosc.udp_client import SimpleUDPClient


OSC_HOST = "127.0.0.1"

CAMERAS = [
    ("A", "rtsp://Takayoshi:Takayoshi@192.168.50.10:554/stream1", 6000),
    ("B", "rtsp://Takayoshi:Takayoshi@192.168.50.11:554/stream1", 6001),
    ("C", "rtsp://Takayoshi:Takayoshi@192.168.50.12:554/stream1", 6002),
    ("D", "rtsp://Takayoshi:Takayoshi@192.168.50.13:554/stream1", 6003),
]

SEND_HZ = 20.0
SEND_INTERVAL = 1.0 / SEND_HZ

PROC_SCALE = 0.5

GRAB_DISCARD = 1

SMOOTH_ALPHA = 0.35

MAX_JUMP_DIST = 30.0

FPS_REPORT_INTERVAL = 1.0

MP_MODEL_COMPLEXITY = 0
MP_MIN_DET = 0.45
MP_MIN_TRK = 0.45


mp_hands = mp.solutions.hands


@dataclass
class SharedFrame:
    lock: threading.Lock
    frame: Optional[any] = None
    running: bool = True


@dataclass
class CamState:
    name: str
    url: str
    port: int
    cap: cv2.VideoCapture
    osc: SimpleUDPClient
    shared: SharedFrame

    has_prev: bool = False
    sx: float = 0.0
    sy: float = 0.0

    last_send_t: float = 0.0

    loop_count: int = 0
    last_fps_t: float = 0.0

    cap_thread: Optional[threading.Thread] = None
    proc_thread: Optional[threading.Thread] = None


def dist2(ax: float, ay: float, bx: float, by: float) -> float:
    dx = ax - bx
    dy = ay - by
    return dx * dx + dy * dy


def capture_loop(cam: CamState):
    print(f"[{cam.name}] CAP thread start")
    while cam.shared.running:
        for _ in range(GRAB_DISCARD):
            cam.cap.grab()

        ret, frame = cam.cap.read()
        if not ret:
            time.sleep(0.02)
            continue

        with cam.shared.lock:
            cam.shared.frame = frame
    print(f"[{cam.name}] CAP thread end")


def maybe_send_fps(cam: CamState, now: float):
    dt = now - cam.last_fps_t
    if dt < FPS_REPORT_INTERVAL:
        return
    fps = cam.loop_count / dt if dt > 0 else 0.0
    try:
        cam.osc.send_message(f"/hand_fps/{cam.name}", float(fps))
    except Exception as e:
        print(f"[{cam.name}] FPS OSC error: {e}")

    print(f"[{cam.name}] loopFPS={fps:5.1f}")

    cam.loop_count = 0
    cam.last_fps_t = now


def process_loop(cam: CamState):
    print(f"[{cam.name}] PROC thread start  osc={OSC_HOST}:{cam.port}")

    cam.last_send_t = time.time()
    cam.last_fps_t = time.time()

    with mp_hands.Hands(
        max_num_hands=1,
        model_complexity=MP_MODEL_COMPLEXITY,
        min_detection_confidence=MP_MIN_DET,
        min_tracking_confidence=MP_MIN_TRK,
    ) as hands:

        while cam.shared.running:
            with cam.shared.lock:
                frame = cam.shared.frame

            if frame is None:
                time.sleep(0.005)
                continue

            if 0 < PROC_SCALE < 1.0:
                proc = cv2.resize(
                    frame, None,
                    fx=PROC_SCALE, fy=PROC_SCALE,
                    interpolation=cv2.INTER_AREA
                )
            else:
                proc = frame

            rgb = cv2.cvtColor(proc, cv2.COLOR_BGR2RGB)
            result = hands.process(rgb)

            now = time.time()
            cam.loop_count += 1
            maybe_send_fps(cam, now)

            if not result.multi_hand_landmarks:
                continue

            lm = result.multi_hand_landmarks[0].landmark[8]

            x = float(lm.x) * 100.0
            y = (1.0 - float(lm.y)) * 100.0

            if cam.has_prev:
                if dist2(x, y, cam.sx, cam.sy) > (MAX_JUMP_DIST * MAX_JUMP_DIST):
                    continue
                cam.sx = cam.sx + SMOOTH_ALPHA * (x - cam.sx)
                cam.sy = cam.sy + SMOOTH_ALPHA * (y - cam.sy)
            else:
                cam.sx, cam.sy = x, y
                cam.has_prev = True

            if (now - cam.last_send_t) >= SEND_INTERVAL:
                try:
                    cam.osc.send_message(f"/hand/{cam.name}", [cam.sx, cam.sy])
                except Exception as e:
                    print(f"[{cam.name}] OSC error: {e}")
                cam.last_send_t = now

    print(f"[{cam.name}] PROC thread end")


def open_camera(url: str) -> cv2.VideoCapture:
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    try:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    except Exception:
        pass
    return cap


def main():
    cams: List[CamState] = []

    for name, url, port in CAMERAS:
        cap = open_camera(url)
        if not cap.isOpened():
            print(f"[{name}] ERROR: cannot open RTSP: {url}")
            continue

        osc = SimpleUDPClient(OSC_HOST, int(port))
        shared = SharedFrame(lock=threading.Lock(), frame=None, running=True)

        cam = CamState(
            name=name, url=url, port=int(port),
            cap=cap, osc=osc, shared=shared
        )
        cams.append(cam)

    if not cams:
        print("[FATAL] no cameras opened.")
        return

    for cam in cams:
        cam.cap_thread = threading.Thread(target=capture_loop, args=(cam,), daemon=True)
        cam.proc_thread = threading.Thread(target=process_loop, args=(cam,), daemon=True)
        cam.cap_thread.start()
        cam.proc_thread.start()

    print("[INFO] running. Ctrl+C to stop.")

    try:
        while True:
            time.sleep(0.3)
    except KeyboardInterrupt:
        print("[INFO] stopping...")
    finally:
        for cam in cams:
            cam.shared.running = False

        for cam in cams:
            if cam.cap_thread:
                cam.cap_thread.join(timeout=1.0)
            if cam.proc_thread:
                cam.proc_thread.join(timeout=1.0)

        for cam in cams:
            try:
                cam.cap.release()
            except Exception:
                pass

        print("[INFO] stopped.")


if __name__ == "__main__":
    main()