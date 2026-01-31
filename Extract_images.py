import cv2
import os
import time
import globals_control

# -------------------------------
# SETTINGS
# -------------------------------
stop_flag = False
VIDEO_FOLDER = "videos"
OUTPUT_ROOT = "input_images"
CHECK_INTERVAL = 60  # 5 minutes
SUPPORTED_EXTENSIONS = (".mp4", ".avi", ".mov", ".mkv")
# -------------------------------

def extract_frames(video_path, save_folder):
    """Extract 1 frame per second from video and save inside the video folder."""
    os.makedirs(save_folder, exist_ok=True)

    video = cv2.VideoCapture(video_path)
    fps = video.get(cv2.CAP_PROP_FPS)        # Original FPS (ex: 30)
    # frame_interval = int(fps)                # Skip frames so we save only 1 frame/sec

    target_fps = 20                          # <<<<<<<< 10 FPS YOU WANT
    frame_interval = int(fps / target_fps)

    if frame_interval < 1:
        frame_interval = 1

    count = 0
    frame_number = 0

    while True:
        success, frame = video.read()
        if not success:
            break

        # Save ONLY 1 frame per second
        if frame_number % frame_interval == 0:
            frame_path = os.path.join(save_folder, f"frame_{count:05d}.jpg")
            cv2.imwrite(frame_path, frame)
            count += 1

        frame_number += 1

    video.release()
    return count   

def start_extractor():
    print("🔄 Auto video processor started... Checking folder every 5 minutes.\n")

    while not globals_control.stop_flag:               
        for file_name in os.listdir(VIDEO_FOLDER):
            if file_name.lower().endswith(SUPPORTED_EXTENSIONS):

                video_path = os.path.join(VIDEO_FOLDER, file_name)
                video_name = os.path.splitext(file_name)[0]

                # Folder structure: processed / video_name
                video_folder = os.path.join(OUTPUT_ROOT, video_name)

                # ❌ ZERO-BYTE VIDEO CHECK (ADD HERE)
                if os.path.getsize(video_path) == 0:
                    print(f"❌ Zero-byte video detected: {file_name}")
                    os.remove(video_path)
                    continue

                # Skip if already processed
                done_flag_path = os.path.join(video_folder, "_DONE.flag")
                
                if os.path.exists(done_flag_path):
                    print(f"⏭ Already extracted: {file_name}")
                    continue

                print(f"📥 Processing new video: {file_name}")

                # Create video folder
                os.makedirs(video_folder, exist_ok=True)

                try:
                    # extract_frames(video_path, video_folder)
                    # success = extract_frames(video_path, video_folder)
                    frame_count = extract_frames(video_path, video_folder)

                    print(f"✅ 1 FPS frames extracted for: {file_name}")

                     # ❌ No frames → clean everything
                    if frame_count == 0:
                        print(f"❌ No frames extracted from {file_name}")

                        try:
                            os.rmdir(video_folder)
                        except:
                            pass

                        os.remove(video_path)
                        print(f"🗑 Deleted empty video: {file_name}")
                        continue

                    # ✅ Frames exist
                    with open(done_flag_path, "w") as f:
                        f.write("completed")

                    os.remove(video_path)
                    print(f"✅ Extracted {frame_count} frames | 🗑 Deleted: {file_name}")

                    # Create done flag inside the processed folder
                    # done_flag_path = os.path.join(video_folder, "_DONE.flag")
                    # with open(done_flag_path, "w") as f:
                    #     f.write("completed")

                    # images = [
                    #         f for f in os.listdir(video_folder)
                    #         if f.lower().endswith((".jpg", ".png"))
                    #     ]
                    
                    # if success and len(images) > 0:
                    #     with open(done_flag_path, "w") as f:
                    #         f.write("completed")
                    #     os.remove(video_path)
                    #     print(f"🗑 Deleted: {file_name}")
                    # else:
                    #     print("❌ Extraction failed, DONE flag NOT created")
                    #     continue

                    # Delete original video
                    # os.remove(video_path)
                    # print(f"🗑 Deleted: {file_name}")

                except Exception as e:
                    print(f"❌ Error processing {file_name}: {e}")

        print("⏳ Waiting 5 minutes for next scan...\n")
        time.sleep(CHECK_INTERVAL)

# process_videos()
# start_extractor()
# ------------------------------------------------------------------------------
