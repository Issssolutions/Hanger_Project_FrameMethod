import os
import cv2
import time
from ultralytics import YOLO
import easyocr
import mysql.connector
from datetime import datetime
import openpyxl
import threading
import globals_control
import shutil
import sys

# stop_flag = False
last_logged_finalized = None
manual_start_value = None
manual_end_value = None
last_committed_number = None
total_count = 0

def get_hour_column(ts):
    hour = ts.hour

    if 9 <= hour < 10:
        return "Hour1"
    elif 10 <= hour < 11:
        return "Hour2"
    elif 11 <= hour < 12:
        return "Hour3"
    elif 12 <= hour < 13:
        return "Hour4"
    elif 13 <= hour < 14:
        return "Hour5"
    elif 14 <= hour < 15:
        return "Hour6"
    elif 15 <= hour < 16:
        return "Hour7"
    elif 16 <= hour < 17:
        return "Hour8"
    elif 17 <= hour < 18:
        return "Hour9"
    else:
        return None
        
def insert_final_log(finalized_value):
    global last_logged_finalized

    if last_logged_finalized == finalized_value:
        print(f"⏭ Skipped consecutive duplicate {finalized_value}")
        return

    conn = mysql.connector.connect(
        host="localhost",
        user="root",
        password="isss@123",
        database="Hanger_Detection"
    )
    cursor = conn.cursor()

    now = datetime.now()
    cursor.execute("""
        INSERT INTO HangerFinalLog (Finalized, WorkDate, WorkTime)
        VALUES (%s, %s, %s)
    """, (finalized_value, now.date(), now.time()))

    conn.commit()
    cursor.close()
    conn.close()

    last_logged_finalized = finalized_value

def ensure_hourly_row(cursor, work_date, cfg):
    cursor.execute("""
        INSERT IGNORE INTO HourlyProduction
        (WorkDate, FactoryName, LineName, StyleName, Target, OrderNo, OrderStatus)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """, (
        work_date,
        cfg["factory_name"],
        cfg["line_name"],
        cfg["style_name"],
        cfg["target"],
        cfg["order_no"],
        cfg["order_status"]
    ))

def reset_session():
    global total_count
    global last_committed_number
    global manual_start_value
    global manual_end_value
    global last_logged_finalized

    print("♻ Resetting production session")

    total_count = 0
    last_committed_number = None
    manual_start_value = None
    manual_end_value = None
    last_logged_finalized = None

def start_processing():

    cfg = globals_control.production_config
    print("📦 Loaded Production Config:", cfg)

    global last_logged_finalized
    # stop_flag = False
    globals_control.stop_flag = False
    last_logged_finalized = None
    global manual_start_value, last_committed_number, total_count

    try:
        print("▶ Processing started")

        # Create Excel workbook
        excel_path = "hanger_output_30fps_reverse_new.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Hanger Data"

        # Write column headers
        ws.append(["Frame OCR", "Finalized", "Total"])
        wb.save(excel_path)

        # ----------------------------------------------------------
        # DATABASE CONNECTION
        # ----------------------------------------------------------
        conn = mysql.connector.connect(
            host="localhost",
            user="root",
            password="isss@123",
            database="Hanger_Detection"
        )
        cursor = conn.cursor()

        # ----------------------------------------------------------
        # ENSURE HOURLY ROW EXISTS (VERY IMPORTANT)
        # ----------------------------------------------------------
        cfg = globals_control.production_config
        work_date = datetime.now().date()

        ensure_hourly_row(cursor, work_date, cfg)
        conn.commit()

        # ----------------------------------------------------------
        # YOLO MODEL + OCR
        # ----------------------------------------------------------
        # model = YOLO("models/best (8).pt")
        # model = YOLO("models/best.pt")

        def resource_path(relative):
            if hasattr(sys, "_MEIPASS"):
                return os.path.join(sys._MEIPASS, relative)
            return os.path.join(os.getcwd(), relative)
        
        model = YOLO(resource_path("models/best.pt"))

        ocr_reader = easyocr.Reader(['en'], gpu=True)

        # ----------------------------------------------------------
        # SETTINGS
        # ----------------------------------------------------------
        FRAME_INPUT = "input_images"
        FRAME_OUTPUT = "detected_images"

        ROI_X1, ROI_Y1 = 50, 10
        ROI_X2, ROI_Y2 = 300, 600

        os.makedirs(FRAME_OUTPUT, exist_ok=True)

        # ----------------------------------------------------------
        # PRO STABILIZATION VARIABLES
        # ----------------------------------------------------------
        last_committed_number = None
        total_count = 0

        # ----------------------------------------------------------
        # MANUAL START INJECTION (CORRECT PLACE)
        # ----------------------------------------------------------
        if manual_start_value is not None:
            print(f"🟢 Manual START injected: {manual_start_value}")

            last_committed_number = manual_start_value
            # total_count = 1   # inclusive count
            total_count = 1

            # ✅ Save manual start count into DB also (count = 1)
            now_dt = datetime.now()
            hour_col = get_hour_column(now_dt)
            work_date = now_dt.date()
            cfg = globals_control.production_config

            if hour_col:
                cursor.execute(f"""
                    UPDATE HourlyProduction
                    SET {hour_col} = {hour_col} + %s,
                        Total = Total + %s
                    WHERE WorkDate = %s
                    AND FactoryName = %s
                    AND LineName = %s
                    AND StyleName = %s
                    AND OrderNo = %s
                """, (
                    1,  # ✅ manual start count
                    1,
                    work_date,
                    cfg["factory_name"],
                    cfg["line_name"],
                    cfg["style_name"],
                    cfg["order_no"]
                ))
                conn.commit()
 
            insert_final_log(manual_start_value)

            ws.append(["", f"Manual Start {manual_start_value}", total_count])
            wb.save(excel_path)

        candidate_number = None
        candidate_frames = 0
        frames_since_last_detect = 0

        STABLE_FRAMES = 3
        MAX_GAP = 2

        stable_text = ""

        def insert_debug_log(frame_ocr=None, finalized=None):
            try:
                conn = mysql.connector.connect(
                    host="localhost",
                    user="root",
                    password="isss@123",
                    database="Hanger_Detection",
                    autocommit=True
                )
                cur = conn.cursor()
                cur.execute(
                    "INSERT INTO HangerDebugLog (FrameOCR, Finalized) VALUES (%s, %s)",
                    (frame_ocr, finalized)
                )
            except Exception as e:
                print(f"❌ Debug log DB error: {e}")
            finally:
                try:
                    cur.close()
                    conn.close()
                except:
                    pass
            # conn.commit()

        # ----------------------------------------------------------
        # BLUR CHECK
        # ----------------------------------------------------------
        def is_blurry(img, thresh=80):
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            fm = cv2.Laplacian(gray, cv2.CV_64F).var()
            return fm < thresh

        # # ----------------------------------------------------------
        # # READ ALL FRAMES
        # # ----------------------------------------------------------
        # images = sorted([
        #     f for f in os.listdir(FRAME_INPUT)
        #     if f.lower().endswith((".jpg", ".jpeg", ".png"))
        # ])

        # ----------------------------------------------------------
        # READ INPUT FOLDERS (1-MIN FOLDERS)
        # ----------------------------------------------------------
        # input_folders = sorted([
        #     d for d in os.listdir(FRAME_INPUT)
        #     if os.path.isdir(os.path.join(FRAME_INPUT, d))
        # ])

        # print(f"📁 Total Folders Found: {len(input_folders)}")
        frame_index = 0
        print("🔁 Detector waiting for folders...")

        while not globals_control.stop_flag:
            folders = sorted([
            d for d in os.listdir(FRAME_INPUT)
            if os.path.isdir(os.path.join(FRAME_INPUT, d))
            ])

            # if not input_folders:
            #     print("❌ No folders found inside input_images")
            #     return

            if not folders:
                time.sleep(2)
                continue


            # print(f"\n📸 Total Frames Found: {len(images)}\n")
            # if not images:
            #     print("❌ No images found in input_images folder")
            #     return

            # ----------------------------------------------------------
            # START PROCESSING FRAMES
            # ----------------------------------------------------------
            # for frame_index, img_name in enumerate(images, start=1):
            any_processed = False
            for folder_name in folders:

                frame_index = 0
                candidate_number = None
                candidate_frames = 0
                frames_since_last_detect = 0
                stable_text = ""

                folder_input_path = os.path.join(FRAME_INPUT, folder_name)
                folder_output_path = os.path.join(FRAME_OUTPUT, folder_name)

                done_flag = os.path.join(folder_input_path, "_DONE.flag")
                processed_flag = os.path.join(folder_input_path, "_PROCESSED.flag")

                # Skip if extractor not finished
                if not os.path.exists(done_flag):
                    continue

                # ⛔ already processed by detector
                if os.path.exists(processed_flag):
                    continue

                any_processed = True

                os.makedirs(folder_output_path, exist_ok=True)

                print(f"\n📂 Processing Folder: {folder_name}")

                images = sorted([
                    f for f in os.listdir(folder_input_path)
                    if f.lower().endswith((".jpg", ".jpeg", ".png"))
                ])

                if not images:
                    print(f"⚠ No images in {folder_name}")
                    continue

                #  # ✅ STOP BUTTON CHECK (VERY IMPORTANT)
                # if stop_flag:
                #     print("⏹ Processing stopped by user")
                #     break
                for img_name in images:

                # img_path = os.path.join(FRAME_INPUT, img_name)
                # frame = cv2.imread(img_path)

                # if frame is None:
                #     print("❌ Error reading:", img_name)
                #     continue
                    frame_index += 1

                    # if stop_flag:
                    if globals_control.stop_flag:
                        print("⏹ Processing stopped by user")
                        return

                    img_path = os.path.join(folder_input_path, img_name)
                    frame = cv2.imread(img_path)

                    if frame is None:
                        print("❌ Error reading:", img_name)
                        continue

                    H, W = frame.shape[:2]

                    # ROI clipping
                    x1 = max(0, min(ROI_X1, W - 1))
                    y1 = max(0, min(ROI_Y1, H - 1))
                    x2 = max(0, min(ROI_X2, W - 1))
                    y2 = max(0, min(ROI_Y2, H - 1))

                    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 2)
                    roi = frame[y1:y2, x1:x2]

                    current_number = None
                    best_box = None

                    # ----------------------------------------------------------
                    # YOLO DETECTION FOR BEST BOX
                    # ----------------------------------------------------------
                    try:
                        results = model(roi, conf=0.4)
                    except Exception as e:
                        print(f"❌ YOLO failed: {e}")
                        continue
                    r = results[0]

                    if len(r.boxes) > 0:
                        best_area = 0
                        for box in r.boxes:
                            bx1, by1, bx2, by2 = map(int, box.xyxy[0])
                            area = (bx2 - bx1) * (by2 - by1)
                            if area > best_area:
                                best_area = area
                                best_box = (bx1, by1, bx2, by2)

                    # ----------------------------------------------------------
                    # OCR PROCESS
                    # ----------------------------------------------------------
                    if best_box is not None:
                        bx1, by1, bx2, by2 = best_box
                        cv2.rectangle(frame, (x1+bx1, y1+by1), (x1+bx2, y1+by2), (255, 0, 0), 2)

                        crop = roi[by1:by2, bx1:bx2]

                        if crop.size != 0 and not is_blurry(crop):

                            crop_big = cv2.resize(crop, None, fx=2.5, fy=2.5)
                            try:
                                ocr_result = ocr_reader.readtext(crop_big, detail=0)
                            except Exception as e:
                                print(f"❌ OCR failed: {e}")
                                ocr_result = []

                            if len(ocr_result) > 0:
                                raw = max(ocr_result, key=len)
                                digits = "".join([c for c in raw if c.isdigit()])

                                if 0 < len(digits) <= 3:

                                    box_width = bx2 - bx1
                                    min_width = {1:25, 2:40, 3:60}[len(digits)]

                                    if box_width >= min_width:
                                        value = int(digits)
                                        if 1 <= value <= 200:
                                            current_number = value
                                            print(f"✅ Frame {frame_index}: OCR → {current_number}")
                                    
                                            ocr_text = f"Frame {frame_index}: OCR → {current_number}"
                                            insert_debug_log(frame_ocr=ocr_text)

                                            ws.append([ocr_text, "", ""])
                                            wb.save(excel_path)

                    # ----------------------------------------------------------
                    # NUMBER STABILIZATION LOGIC
                    # ----------------------------------------------------------
                    if current_number is not None:
                        frames_since_last_detect = 0

                        if candidate_number is None:
                            candidate_number = current_number
                            candidate_frames = 1

                        else:
                            cand = str(candidate_number)
                            cur = str(current_number)

                            same = (
                                cand == cur or
                                cur.startswith(cand) or
                                cand.startswith(cur)
                            )

                            if same:
                                if len(cur) > len(cand) or (len(cur)==len(cand) and current_number > candidate_number):
                                    candidate_number = current_number

                                candidate_frames += 1

                            else:
                                if candidate_frames >= STABLE_FRAMES:
                                    stable = candidate_number
                                    final_text = f"Finalized {stable}"
                                    stable_text = final_text
                                    print(final_text)
                                    insert_debug_log(finalized=final_text)
                                    # insert_final_log(stable)


                                    ws.append(["", final_text, ""])
                                    wb.save(excel_path)

                                    # ---------------------------------------------------
                                    # FINAL COUNTING LOGIC (FULLY UPDATED)
                                    # ---------------------------------------------------
                                    MAX = 200
                                    MAX_FORWARD_JUMP = 40
                                    MAX_JUMP_ALLOWED = 40
                                    LOOP_START = 170

                                    last = last_committed_number
                                    now = stable
                                    added = 0

                                    # if last is None:
                                    #     added = 1
                                    #     total_count = 1
                                    if last is None:
                                        # First hanger detected → count it
                                        added = 1
                                        # total_count += 1
                                        # first_hanger_counted = True
                                    elif manual_start_value is not None and last == manual_start_value:
                                        # First OCR after manual start
                                        added = now - last     # inclusive
                                        manual_start_value = None  # consume manual start
                                    else:

                                        # CASE 1 — Normal forward counting
                                        if now > last:
                                            forward_jump = now - last
                                            if forward_jump <= MAX_FORWARD_JUMP:
                                                added = forward_jump
                                            else:
                                                print(f"⚠ Ignoring unrealistic forward jump {last} → {now} (jump={forward_jump})")
                                                added = 0

                                        # CASE 2 — Loop detection
                                        else:
                                            loop_dist = (MAX - last) + now
                                            if last >= LOOP_START and loop_dist > MAX_JUMP_ALLOWED:
                                                added = loop_dist
                                            else:
                                                print(f"⚠ Ignoring wrong OCR backward jump {last} → {now} (loop_dist={loop_dist})")
                                                added = 0

                                    total_count += added

                                    if added > 0:
                                        print(f"➕ Added {added} (Total = {total_count})")
                                        ws.append(["", "", total_count])
                                        wb.save(excel_path)

                                        # ✅ ONLY VALID NUMBERS STORED
                                        insert_final_log(now)

                                        # -------------------------------
                                        # HOURLY PRODUCTION UPDATE
                                        # -------------------------------
                                        now_dt = datetime.now()
                                        hour_col = get_hour_column(now_dt)
                                        work_date = now_dt.date()

                                        cfg = globals_control.production_config

                                        if hour_col:
                                            # cursor.execute("""
                                            #     INSERT INTO HourlyProduction
                                            #     (WorkDate, FactoryName, LineName, StyleName, Target, OrderNo, OrderStatus)
                                            #     VALUES (%s, %s, %s, %s, %s, %s, %s)
                                            #     ON DUPLICATE KEY UPDATE
                                            #         {0} = {0} + %s,
                                            #         Total = Total + %s
                                            # """.format(hour_col), (
                                            #     work_date,
                                            #     "Factory-A",
                                            #     "Line-1",
                                            #     "Style-XYZ",
                                            #     500,
                                            #     "ORD-123",
                                            #     "Running",
                                            #     added,
                                            #     added
                                            # ))

                                            cursor.execute(f"""
                                                UPDATE HourlyProduction
                                                SET {hour_col} = {hour_col} + %s,
                                                    Total = Total + %s
                                                WHERE WorkDate = %s
                                                AND FactoryName = %s
                                                AND LineName = %s
                                                AND StyleName = %s
                                                AND OrderNo = %s
                                            """, (
                                                added,
                                                added,
                                                work_date,
                                                cfg["factory_name"],
                                                cfg["line_name"],
                                                cfg["style_name"],
                                                cfg["order_no"]
                                            ))

                                            conn.commit()
                                        last_committed_number = now
                                        stable_text = ""

                                candidate_number = current_number
                                candidate_frames = 1

                    else:
                        frames_since_last_detect += 1

                        if candidate_number is not None and frames_since_last_detect > MAX_GAP:
                            if candidate_frames >= STABLE_FRAMES:
                                stable = candidate_number
                                final_text = f"Finalized {stable}"
                                stable_text = final_text
                                print(final_text)
                                insert_debug_log(finalized=final_text)
                                # insert_final_log(stable)

                                ws.append(["", final_text, ""])
                                wb.save(excel_path)

                                # REUSE FINAL COUNTING LOGIC FOR GAP FINALIZATION
                                MAX = 200
                                MAX_FORWARD_JUMP = 40
                                MAX_JUMP_ALLOWED = 40
                                LOOP_START = 170

                                last = last_committed_number
                                now = stable
                                added = 0

                                # if last is None:
                                #     added = 1
                                #     total_count = 1

                                if last is None:
                                    # First hanger detected → count it
                                    added = 1
                                    # total_count += 1
                                    # first_hanger_counted = True
                                elif manual_start_value is not None and last == manual_start_value:
                                    added = now - last   # inclusive
                                    manual_start_value = None
                                else:

                                    if now > last:
                                        forward_jump = now - last
                                        if forward_jump <= MAX_FORWARD_JUMP:
                                            added = forward_jump
                                        else:
                                            print(f"⚠ Ignoring unrealistic forward jump {last} → {now}")
                                            added = 0
                                    else:
                                        loop_dist = (MAX - last) + now
                                        if last >= LOOP_START and loop_dist > MAX_JUMP_ALLOWED:
                                            added = loop_dist
                                        else:
                                            print(f"⚠ Ignoring wrong OCR backward jump {last} → {now}")
                                            added = 0

                                total_count += added

                                if added > 0:
                                    print(f"➕ Added {added} (Total = {total_count})")
                                    ws.append(["", "", total_count])
                                    wb.save(excel_path)
                
                                    # ✅ ONLY VALID NUMBERS STORED
                                    insert_final_log(now)

                                    # -------------------------------
                                    # HOURLY PRODUCTION UPDATE
                                    # -------------------------------
                                    now_dt = datetime.now()
                                    hour_col = get_hour_column(now_dt)
                                    work_date = now_dt.date()

                                    cfg = globals_control.production_config

                                    if hour_col:
                                        # cursor.execute("""
                                        #     INSERT INTO HourlyProduction
                                        #     (WorkDate, FactoryName, LineName, StyleName, Target, OrderNo, OrderStatus)
                                        #     VALUES (%s, %s, %s, %s, %s, %s, %s)
                                        #     ON DUPLICATE KEY UPDATE
                                        #         {0} = {0} + %s,
                                        #         Total = Total + %s
                                        # """.format(hour_col), (
                                        #     work_date,
                                        #     "Factory-A",
                                        #     "Line-1",
                                        #     "Style-XYZ",
                                        #     500,
                                        #     "ORD-123",
                                        #     "Running",
                                        #     added,
                                        #     added
                                        # ))
                                        cursor.execute(f"""
                                            UPDATE HourlyProduction
                                            SET {hour_col} = {hour_col} + %s,
                                                Total = Total + %s
                                            WHERE WorkDate = %s
                                            AND FactoryName = %s
                                            AND LineName = %s
                                            AND StyleName = %s
                                            AND OrderNo = %s
                                        """, (
                                            added,
                                            added,
                                            work_date,
                                            cfg["factory_name"],
                                            cfg["line_name"],
                                            cfg["style_name"],
                                            cfg["order_no"]
                                        ))

                                        conn.commit()
                                    last_committed_number = now
                                    stable_text = ""

                            candidate_number = None
                            candidate_frames = 0

                    # ----------------------------------------------------------
                    # DRAW TEXT
                    # ----------------------------------------------------------
                    text = f"Times: {candidate_number} ({candidate_frames}f)" if candidate_number else "Times: -"
                    cv2.putText(frame, text, (50, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,255,0), 2)

                    if stable_text:
                        cv2.putText(frame, stable_text, (50, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255,0,0), 2)

                    # cv2.imwrite(os.path.join(FRAME_OUTPUT, img_name), frame)
                    cv2.putText(frame, f"Total: {total_count}", (30, 120),

                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0,255,0), 2)

                    # cv2.imshow("LIVE HANGER DETECTION", frame)

                    # output_path = os.path.join(FRAME_OUTPUT, img_name)
                    output_path = os.path.join(folder_output_path, img_name)
                    cv2.imwrite(output_path, frame)

                    # cv2.imwrite(output_path, frame)
                with open(processed_flag, "w") as f:
                    f.write("processed")

                conn.commit() 
                print(f"✅ Folder completed: {folder_name}")
                
                # 🔥 DELETE INPUT FOLDER AFTER SUCCESSFUL PROCESSING
                try:
                    shutil.rmtree(folder_input_path)
                    print(f"🗑 Deleted input folder: {folder_input_path}")
                except PermissionError:
                    print("⚠ Folder busy, retry later")
                except Exception as e:
                    print(f"❌ Failed to delete folder {folder_input_path}: {e}")

            if not any_processed:
                time.sleep(2)
            
        # ----------------------------------------------------------
        # CLOSE CONNECTION
        # ----------------------------------------------------------
        cursor.close()
        conn.close()

        print("\n✅ All Frames Processed with Stable Intelligent Counting Logic")

        print("✅ Processing finished")

    except mysql.connector.Error as db_err:
            print(f"❌ DB Error: {db_err}")

    except cv2.error as cv_err:
        print(f"❌ OpenCV Error: {cv_err}")

    except Exception as e:
        print(f"🔥 CRITICAL PROCESSING ERROR: {e}")

    finally:
        print("🧹 Cleaning up processing thread")
        globals_control.stop_flag = True
        
def stop_processing():
    # stop_flag = True
    globals_control.stop_flag = True

def apply_manual_end():
    global manual_end_value, last_committed_number, total_count

    if manual_end_value is None or last_committed_number is None:
        print("❌ Manual END ignored (no START or last number)")
        return

    last = last_committed_number
    now = manual_end_value
    MAX = 200

    # ✅ SAME delta logic as normal flow
    if now > last:
        added = now - last
    else:
        added = (MAX - last) + now

    if added <= 0:
        print("⚠ Manual END produced zero count")
        return

    # ✅ Update in-memory total
    total_count += added

    print(f"🔚 Manual END injected: {now}")
    print(f"➕ Added {added}")
    print(f"🏁 FINAL TOTAL: {total_count}")

    # ✅ Store finalized number
    insert_final_log(now)

    # ---------------------------------
    # ✅ HOURLY PRODUCTION UPDATE
    # ---------------------------------
    conn = mysql.connector.connect(
        host="localhost",
        user="root",
        password="isss@123",
        database="Hanger_Detection"
    )
    cursor = conn.cursor()


    now_dt = datetime.now()
    hour_col = get_hour_column(now_dt)
    work_date = now_dt.date()
    cfg = globals_control.production_config

    if hour_col:
        # cursor.execute(f"""
        #     INSERT INTO HourlyProduction
        #     (WorkDate, FactoryName, LineName, StyleName, Target, OrderNo, OrderStatus)
        #     VALUES (%s, %s, %s, %s, %s, %s, %s)
        #     ON DUPLICATE KEY UPDATE
        #         {hour_col} = {hour_col} + %s,
        #         Total = Total + %s
        # """, (
        #     work_date,
        #     "Factory-A",
        #     "Line-1",
        #     "Style-XYZ",
        #     500,
        #     "ORD-123",
        #     "Running",
        #     added,
        #     added
        # ))

        cursor.execute(f"""
    UPDATE HourlyProduction
    SET {hour_col} = {hour_col} + %s,
        Total = Total + %s
    WHERE WorkDate = %s
      AND FactoryName = %s
      AND LineName = %s
      AND StyleName = %s
      AND OrderNo = %s
""", (
    added,
    added,
    work_date,
    cfg["factory_name"],
    cfg["line_name"],
    cfg["style_name"],
    cfg["order_no"]
))

        conn.commit()

    cursor.close()
    conn.close()

    # ✅ IMPORTANT
    last_committed_number = now

# start_processing()