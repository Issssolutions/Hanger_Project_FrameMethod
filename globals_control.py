stop_flag = False
CAMERA_SOURCE = None

production_config = {
    "factory_name": None,
    "line_name": None,
    "style_name": None,
    "target": None,
    "order_no": None,
    "order_status": "Running"
}

model = None
ocr_reader = None

# ✅ NEW (for Snapshot API)
CAMERA_IP = None
CAMERA_USERNAME = None
CAMERA_PASSWORD = None

# ✅ CAMERA HEALTH STATUS
CAMERA_STATUS = "idle"     # idle / connected / disconnected
CAMERA_ERROR = ""          # last error message
LAST_FRAME_TIME = None     # last success snapshot time
