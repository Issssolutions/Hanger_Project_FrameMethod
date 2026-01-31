import os
import time
import cv2
import numpy as np
import requests
from requests.auth import HTTPDigestAuth
from datetime import datetime
import globals_control
import traceback

# ==============================
# CONFIG
# ==============================
FPS = 20
DELAY = 1 / FPS
SPLIT_SECONDS = 60

INPUT_ROOT = "input_images"
os.makedirs(INPUT_ROOT, exist_ok=True)

def start_snapshot_extractor():
    """
    Save images directly from Hikvision Snapshot URL
    Folder structure:
      input_images/
         2026-01-14_10-30-00/
              frame_00001.jpg
              frame_00002.jpg
              ...
              _DONE.flag
    """

    # ✅ Get camera info from globals
    ip = globals_control.CAMERA_IP
    # ip = '192.168.1.31'
    # username = globals_control.CAMERA_USERNAME
    # password = globals_control.CAMERA_PASSWORD
    # ip = 'http://192.168.1.31/'
    username = 'admin'
    password = 'user@123'

    # Hikvision snapshot URL
    url = f"http://{ip}/ISAPI/Streaming/channels/602/picture"

    # url = "http://192.168.1.31/ISAPI/Streaming/channels/401/picture"

    print("📸 Snapshot extractor started...")
    print("✅ Saving images at:", FPS, "FPS")

    segment_start = time.time()
    segment_folder = None
    frame_count = 0

    while not globals_control.stop_flag:

        # ✅ New 1-minute folder create
        if segment_folder is None or (time.time() - segment_start >= SPLIT_SECONDS):

            # ✅ if previous folder exists, mark done
            if segment_folder is not None:
                done_flag_path = os.path.join(segment_folder, "_DONE.flag")
                with open(done_flag_path, "w") as f:
                    f.write("completed")
                print(f"✅ Folder completed: {segment_folder} | Frames saved: {frame_count}")

            # ✅ start new folder
            folder_name = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            segment_folder = os.path.join(INPUT_ROOT, folder_name)
            os.makedirs(segment_folder, exist_ok=True)

            print(f"\n📂 New 1-minute folder started: {segment_folder}")

            segment_start = time.time()
            frame_count = 0

        # ✅ GET Snapshot
        try:
            r = requests.get(url, auth=HTTPDigestAuth(username, password), timeout=5)

            if r.status_code == 200:
                img = np.frombuffer(r.content, np.uint8)
                frame = cv2.imdecode(img, cv2.IMREAD_COLOR)

                if frame is not None:
                    # ✅ CAMERA CONNECTED SUCCESS
                    globals_control.CAMERA_STATUS = "connected"
                    globals_control.CAMERA_ERROR = ""
                    globals_control.LAST_FRAME_TIME = time.time()

                    frame_count += 1
                    frame_path = os.path.join(segment_folder, f"frame_{frame_count:05d}.jpg")
                    cv2.imwrite(frame_path, frame)
                else:
                    # frame decode failed
                    globals_control.CAMERA_STATUS = "disconnected"
                    globals_control.CAMERA_ERROR = "Camera frame decode failed"
            else:
                globals_control.CAMERA_STATUS = "disconnected"
                globals_control.CAMERA_ERROR = f"Camera HTTP Error {r.status_code}"
                print("❌ Failed status code:", r.status_code)
        except Exception as e:
            globals_control.CAMERA_STATUS = "disconnected"
            globals_control.CAMERA_ERROR = f"{type(e).__name__}: {str(e)}"
            print("❌ Snapshot request failed:", e)
            time.sleep(1)
            continue

        time.sleep(DELAY)

    # ✅ Stop cleanup
    if segment_folder is not None:
        done_flag_path = os.path.join(segment_folder, "_DONE.flag")
        with open(done_flag_path, "w") as f:
            f.write("completed")
        print(f"✅ Final folder completed: {segment_folder} | Frames saved: {frame_count}")

    print("⏹ Snapshot extractor stopped")


# start_snapshot_extractor()