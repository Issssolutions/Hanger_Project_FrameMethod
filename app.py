from flask import Flask, render_template, jsonify, request
import threading
import image_new_processing, Extract_images, live_video, snapshot_extractor
import globals_control
import webbrowser
import os,sys
import time 

def resource_path(relative):
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative)
    return os.path.join(os.getcwd(), relative)

# app = Flask(__name__)

app = Flask(
    __name__,
    template_folder=resource_path("templates"),
    static_folder=resource_path("static")
)

# worker = None
is_running = False
threads = []

from urllib.parse import urlparse

# def extract_ip(rtsp_url):
#     try:
#         parsed = urlparse(rtsp_url)
#         return parsed.hostname
#     except:
#         return None

def extract_ip(camera_input):
    camera_input = camera_input.strip()

    # If user entered plain IP directly
    if camera_input.count(".") == 3 and "://" not in camera_input:
        return camera_input

    try:
        parsed = urlparse(camera_input)
        return parsed.hostname
    except:
        return None

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/start", methods=["POST"])
def start():
    # global worker, is_running
    global is_running, threads
    # globals_control.CAMERA_SOURCE = data["camera_ip"]   # RTSP used for live_video
    # globals_control.CAMERA_IP = extract_ip(data["camera_ip"])  # snapshot IP

    # globals_control.CAMERA_USERNAME = "admin"
    # globals_control.CAMERA_PASSWORD = "user@123"

    
    try:
        if is_running:
            return jsonify({"status": "already running"})
    
        data = request.get_json(force=True)

        # Validation
        required = ["start_value", "factory_name", "line_name", "style_name", "target", "order_no", "camera_ip"]

        for k in required:
            if k not in data or data[k] in ("", None):
                return jsonify({"error": f"{k} is required"}), 400
            
        # if not globals_control.CAMERA_SOURCE:
        #     return jsonify({"error": "Camera IP is required"}), 400

        globals_control.CAMERA_SOURCE = data["camera_ip"]
         # ✅ Extract IP for snapshot URL
        cam_ip = extract_ip(data["camera_ip"])
        # if cam_ip is None:
        #     return jsonify({"error": "Invalid RTSP URL. Please enter full RTSP link"}), 400
        
        globals_control.CAMERA_IP = cam_ip
        globals_control.CAMERA_USERNAME = "admin"
        globals_control.CAMERA_PASSWORD = "user@123"

        # START NUMBER
        # image_new_processing.manual_start_value = int(request.json.get("start_value"))
        image_new_processing.manual_start_value = int(data["start_value"])

        # 🔥 DYNAMIC PRODUCTION CONFIG
        globals_control.production_config = {
            "factory_name": data["factory_name"],
            "line_name": data["line_name"],
            "style_name": data["style_name"],
            "target": int(data["target"]),
            "order_no": data["order_no"],
            "order_status": "Running"
        }

          # 🔑 reset stop flag
        globals_control.stop_flag = False

        threads = [
            # threading.Thread(target=live_video.start_recording, daemon=True), #have to change daemon=False when devloping complete for all thread
            # threading.Thread(target=Extract_images.start_extractor, daemon=True),
            threading.Thread(target=snapshot_extractor.start_snapshot_extractor, daemon=True),
            threading.Thread(target=image_new_processing.start_processing, daemon=True),
        ]

        for t in threads:
            t.start()

        is_running = True
        return jsonify({"status": "started"})
    
    except ValueError:
        return jsonify({"error": "Invalid numeric value"}), 400

    except Exception as e:
        is_running = False
        return jsonify({"error": str(e)}), 500

@app.route("/camera-status")
def camera_status():

    last = globals_control.LAST_FRAME_TIME
    frozen = False

    if last is not None:
        if time.time() - last > 10:   # 10 seconds no frame
            frozen = True

    return jsonify({
        "status": globals_control.CAMERA_STATUS,
        "error": globals_control.CAMERA_ERROR,
        "last_frame_time": last,
        "frozen": frozen
    })

from db import get_db

@app.route("/dropdown-data")
def dropdown_data():
    try:
        conn = get_db()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT DISTINCT
                FactoryName, LineName, StyleName, OrderNo
            FROM HourlyProduction
        """)
        rows = cursor.fetchall()

    except Exception as e:
        print("❌ DB ERROR:", e)
        return jsonify({"error": "DB error"}), 500

    finally:
        try:
            cursor.close()
            conn.close()
        except:
            pass

    return jsonify({
        "factories": sorted({r["FactoryName"] for r in rows if r["FactoryName"]}),
        "lines": sorted({r["LineName"] for r in rows if r["LineName"]}),
        "styles": sorted({r["StyleName"] for r in rows if r["StyleName"]}),
        "orders": sorted({r["OrderNo"] for r in rows if r["OrderNo"]}),
    })


def any_thread_dead():
    return any(not t.is_alive() for t in threads)

@app.route("/stop", methods=["POST"])
def stop():
    global is_running
    globals_control.CAMERA_STATUS = "idle"
    globals_control.CAMERA_ERROR = ""
    globals_control.LAST_FRAME_TIME = None

    globals_control.stop_flag = True
    image_new_processing.stop_processing()

    for t in threads:
        if t.is_alive():
            t.join(timeout=2)

    is_running = False
    return jsonify({"status":"stopped"})

@app.route("/end", methods=["POST"])
def end():
    image_new_processing.manual_end_value = int(request.json.get("end_value"))
    image_new_processing.apply_manual_end()

    # 🔥 RESET AFTER END
    image_new_processing.reset_session()
    globals_control.production_config = None
    
    return jsonify({"message":"Manual END applied"})

@app.route("/status")
# def status():
#     running = is_running and not any_thread_dead()
#     return jsonify({"running": running })
def status():
    global is_running
    if is_running and any_thread_dead():
        is_running = False
        globals_control.stop_flag = True
    return jsonify({"running": is_running})

# @app.route("/stats")
# def stats():
#     return jsonify({
#         "running": is_running,
#         "total": image_new_processing.total_count,
#         "last_finalized": image_new_processing.last_committed_number
#     })

@app.route("/stats")
def stats():
    try:
        cfg = globals_control.production_config

        # if session not started
        if not cfg:
            return jsonify({"running": is_running, "total": 0, "last_finalized": None})

        conn = get_db()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT Total
            FROM HourlyProduction
            WHERE WorkDate = CURDATE()
              AND FactoryName = %s
              AND LineName = %s
              AND StyleName = %s
              AND OrderNo = %s
        """, (
            cfg["factory_name"],
            cfg["line_name"],
            cfg["style_name"],
            cfg["order_no"]
        ))

        row = cursor.fetchone()
        db_total = row["Total"] if row and row["Total"] is not None else 0

        return jsonify({
            "running": is_running,
            "total": int(db_total),
            "last_finalized": image_new_processing.last_committed_number
        })

    except Exception as e:
        print("❌ /stats DB error:", e)
        return jsonify({
            "running": is_running,
            "total": image_new_processing.total_count,   # fallback
            "last_finalized": image_new_processing.last_committed_number
        })
    finally:
        try:
            cursor.close()
            conn.close()
        except:
            pass

@app.route("/reset", methods=["POST"])
def reset():
    global is_running

    if is_running:
        return jsonify({"error": "Stop production before reset"}), 400

    image_new_processing.reset_session()
    globals_control.production_config = None

    return jsonify({"status": "reset successful"})

def open_browser():
    webbrowser.open("http://127.0.0.1:5000")

# if __name__ == "__main__":
#     app.run(debug=True)

if __name__ == "__main__":
    # threading.Timer(1.5, open_browser).start()
    # app.run(host="127.0.0.1", port=5000, debug=False)
    app.run(host="0.0.0.0", port=5000, debug=True)

