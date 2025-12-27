from flask import Flask, render_template, jsonify, request
import threading
import image_new_processing, Extract_images, live_video
import globals_control

app = Flask(__name__)
# worker = None
is_running = False
threads = []

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/start", methods=["POST"])
def start():
    # global worker, is_running
    global is_running, threads
    if is_running:
        return jsonify({"status": "already running"})

    # 🔑 reset stop flag
    globals_control.stop_flag = False

    image_new_processing.manual_start_value = int(request.json.get("start_value"))

    # if not is_running:
    #     worker = threading.Thread(target=image_new_processing.start_processing, daemon=True)
    #     worker.start()
    #     is_running = True
    # return jsonify({"status":"started"})
    threads = [
        threading.Thread(target=live_video.start_recording, daemon=True),
        threading.Thread(target=Extract_images.start_extractor, daemon=True),
        threading.Thread(target=image_new_processing.start_processing, daemon=True),
    ]

    for t in threads:
        t.start()

    is_running = True
    return jsonify({"status": "started"})

@app.route("/stop", methods=["POST"])
def stop():
    global is_running
    
    globals_control.stop_flag = True
    image_new_processing.stop_processing()

    is_running = False
    return jsonify({"status":"stopped"})

@app.route("/end", methods=["POST"])
def end():
    image_new_processing.manual_end_value = int(request.json.get("end_value"))
    image_new_processing.apply_manual_end()
    return jsonify({"message":"Manual END applied"})

@app.route("/status")
def status():
    return jsonify({"running":is_running})

if __name__ == "__main__":
    app.run(debug=True)
