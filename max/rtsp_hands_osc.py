#!/usr/bin/env python3

import argparse
import time
import threading

import cv2
import mediapipe as mp
from pythonosc.udp_client import SimpleUDPClient

mp_hands = mp.solutions.hands
mp_drawing = mp.solutions.drawing_utils


def capture_loop(cap, shared):
    print("[CAP] capture thread start")
    while shared["running"]:
        ret, frame = cap.read()
        if not ret:
            time.sleep(0.01)
            continue
        shared["lock"].acquire()
        shared["frame"] = frame
        shared["lock"].release()
    print("[CAP] capture thread end")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", type=str, default="A")
    ap.add_argument("--url", type=str, required=True)
    ap.add_argument("--osc-host", type=str, default="127.0.0.1")
    ap.add_argument("--osc-port", type=int, default=9000)
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--min-interval", type=float, default=0.02)
    ap.add_argument("--scale", type=float, default=0.5, help="処理用スケール(0.3〜0.7推奨)")
    args = ap.parse_args()

    cam_id = args.id
    url = args.url

    print(f"[{cam_id}] open RTSP: {url}")
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        print(f"[{cam_id}] ERROR: cannot open RTSP")
        return

    try:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    except Exception:
        pass

    shared = {
        "frame": None,
        "running": True,
        "lock": threading.Lock(),
    }

    th = threading.Thread(target=capture_loop, args=(cap, shared), daemon=True)
    th.start()

    osc = SimpleUDPClient(args.osc_host, args.osc_port)
    print(f"[{cam_id}] OSC to {args.osc_host}:{args.osc_port}")

    last_send = 0.0
    win_name = f"cam_{cam_id}"

    with mp_hands.Hands(
        max_num_hands=1,
        model_complexity=0,
        min_detection_confidence=0.5,
        min_tracking_confidence=0.5,
    ) as hands:

        while True:
            shared["lock"].acquire()
            frame = shared["frame"].copy() if shared["frame"] is not None else None
            shared["lock"].release()

            if frame is None:
                time.sleep(0.01)
                continue

            if 0 < args.scale < 1.0:
                proc = cv2.resize(
                    frame,
                    None,
                    fx=args.scale,
                    fy=args.scale,
                    interpolation=cv2.INTER_AREA,
                )
            else:
                proc = frame

            rgb = cv2.cvtColor(proc, cv2.COLOR_BGR2RGB)
            result = hands.process(rgb)

            tip_n = None

            if result.multi_hand_landmarks:
                hand_lms = result.multi_hand_landmarks[0]
                lm = hand_lms.landmark[8]
                nx, ny = float(lm.x), float(lm.y)
                tip_n = (nx, ny)

                if args.show:
                    fx = int(nx * frame.shape[1])
                    fy = int(ny * frame.shape[0])
                    cv2.circle(frame, (fx, fy), 8, (0, 255, 0), -1)
                    cv2.putText(
                        frame,
                        f"{cam_id}:({nx:5.3f},{ny:5.3f})",
                        (fx + 10, fy - 10),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6,
                        (0, 255, 0),
                        2,
                    )

            now = time.time()
            if tip_n is not None and (now - last_send) >= args.min_interval:
                addr = f"/hand/{cam_id}"
                osc.send_message(addr, [tip_n[0], tip_n[1]])
                last_send = now

            if args.show:
                cv2.imshow(win_name, frame)
                key = cv2.waitKey(1) & 0xFF
                if key in (27, ord("q")):
                    print(f"[{cam_id}] quit by key")
                    break

    shared["running"] = False
    th.join(timeout=1.0)
    cap.release()
    if args.show:
        cv2.destroyAllWindows()
    print(f"[{cam_id}] done")


if __name__ == "__main__":
    main()