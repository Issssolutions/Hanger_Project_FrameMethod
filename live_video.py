import cv2
import os
import time
from datetime import datetime
import globals_control

# ==========================
# CONFIG
# ==========================
# VIDEO_SOURCE = 0
# VIDEO_SOURCE = "http://192.168.1.15:8080/video" # for mobile camera
# VIDEO_SOURCE = "rtsp://admin:admin123@192.168.0.50:554/Streaming/Channels/101"  # for lan cable
# VIDEO_SOURCE = "rtsp://username:password@192.168.1.108:554/stream1" # for camera ip
SAVE_DIR = "videos"
CLIP_DURATION = 60  # seconds
FPS = 25

os.makedirs(SAVE_DIR, exist_ok=True)

def start_recording():
    # ==========================
    # OPEN CAMERA
    # ==========================
    VIDEO_SOURCE = globals_control.CAMERA_SOURCE
    cap = cv2.VideoCapture(VIDEO_SOURCE)

    # ✅ SET RESOLUTION (ADD THIS)
    # cap.set(cv2.CAP_PROP_FRAME_WIDTH, 480)
    # cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 854)

    # print(
    #     "Requested:", 478, 850,
    #     "Actual:", 
    #     int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
    #     int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    # )

    TARGET_WIDTH = 478
    TARGET_HEIGHT = 850

    if not cap.isOpened():
        print("❌ Camera not opened")
        # exit()
        return

    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")

    clip_count = 1

    print("🎥 Recording started... Press 'q' to stop")

    while not globals_control.stop_flag:
        start_time = time.time()
        frame_count = 0   # 🔥 track frames written

        # Generate filename ONLY ON ATTEMPT
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        filename = f"{timestamp}_{clip_count}.mp4"
        filepath = os.path.join(SAVE_DIR, filename)

        # out = cv2.VideoWriter(filepath, fourcc, FPS, (width, height))
        out = cv2.VideoWriter(filepath, fourcc, FPS, (TARGET_WIDTH, TARGET_HEIGHT))

        if not out.isOpened():
            print("❌ VideoWriter failed to open")
            break

        print(f"▶ Attempt recording: {filename}")

        while time.time() - start_time < CLIP_DURATION:
            ret, frame = cap.read()
            if not ret:
                break

            # ✅ Rotate if needed (portrait)
            frame = cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)

            # out.write(frame)
            # resized = cv2.resize(frame, (TARGET_WIDTH, TARGET_HEIGHT))
            resized = cv2.resize(frame, (TARGET_WIDTH, TARGET_HEIGHT), interpolation=cv2.INTER_AREA)

            out.write(resized)
            frame_count += 1
            # cv2.imshow("Live Feed", resized)

            # frame_count += 1

            # cv2.imshow("Live Feed", frame)
            # if cv2.waitKey(1) & 0xFF == ord('q'):
            #     cap.release()
            #     out.release()
            #     cv2.destroyAllWindows()
            #     print("⏹ Recording stopped")
            #     exit()
            if globals_control.stop_flag:
                break

        out.release()

        # ==========================
        # 🔥 VALIDATION
        # ==========================
        if frame_count == 0:
            # ❌ No frames → delete file
            if os.path.exists(filepath):
                os.remove(filepath)
            print("⚠ No frames captured → video skipped")
            continue   # DO NOT increase clip_count

        # ✅ Valid video
        print(f"✅ Saved {filename} | Frames: {frame_count}")
        clip_count += 1

    # Cleanup
    cap.release()
    # cv2.destroyAllWindows()

