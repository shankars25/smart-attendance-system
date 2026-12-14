from flask import Flask, request, Response, render_template
import cv2, numpy as np, os, time, threading, random, requests

app = Flask(__name__)

ATTENDANCE_RESULT = "IDLE"   # IDLE | PENDING | MARKED | FAILED

UPLOAD_DIR = "uploads"
FACE_DB_DIR = "faces_db"
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(FACE_DB_DIR, exist_ok=True)

# ================= GOOGLE SHEET =================
GOOGLE_SCRIPT_URL = "https://script.google.com/macros/s/AKfycbwWy404DxjQkQS99JgqQbIDsauQZeUuQY0Ba0U-Ql7C34wr7oySfHH1kc2phX4Poo5o/exec"

def send_to_sheet(uid, name, status):

    params = {
        "uid": uid,
        "name": name,
        "id": uid,
        "status": status
    }

    try:
        r = requests.get(GOOGLE_SCRIPT_URL, params=params, timeout=15)
        print("\n=========== GOOGLE SHEET DEBUG ===========")
        print("URL SENT :", r.url)
        print("STATUS   :", r.status_code)
        print("RESPONSE :", r.text)
        print("==========================================\n")
        return r.text.strip()

    except Exception as e:
        print("❌ REQUEST EXCEPTION:", e)
        return "SHEET_ERROR"


# ---------------- GLOBAL STATE ----------------
CURRENT_UID = None
CURRENT_NAME = None

STATE = "IDLE"           # IDLE | FACE_OK | LIVENESS
LIVENESS_CMD = None
LIVENESS_START = None
LIVENESS_TIMEOUT = 10

FACE_X_REF = None
FACE_W_REF = None
NO_FACE_FRAMES = 0

LAST_ACTION = "ENTRY"    # toggles ENTRY → LEAVE
FACE_ATTEMPTS = 0
MAX_FACE_ATTEMPTS = 10


# ========= USER MAP =========
USER_NAMES = {
    "1D05DC05": "Ashish",
    "1AA390C1": "Sakshi"
}


# ---------------- CAMERA ----------------
camera = cv2.VideoCapture(0)
lock = threading.Lock()

face_cascade = cv2.CascadeClassifier("haarcascade_frontalface_default.xml")


# =================================================
def extract_face(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)

    faces = face_cascade.detectMultiScale(gray, 1.2, 5, minSize=(80, 80))
    if len(faces) == 0:
        return None, None

    x, y, w, h = faces[0]
    face = gray[y:y+h, x:x+w]
    face = cv2.resize(face, (200, 200))
    return face, (x, y, w, h)


# =================================================
def train_recognizer(uid):
    user_dir = os.path.join(FACE_DB_DIR, uid)
    if not os.path.exists(user_dir):
        return None

    images, labels = [], []

    for f in os.listdir(user_dir):
        img = cv2.imread(os.path.join(user_dir, f))
        if img is None:
            continue

        face,_ = extract_face(img)
        if face is not None:
            images.append(face)
            labels.append(0)

    if not images:
        return None

    model = cv2.face.LBPHFaceRecognizer_create()
    model.train(images, np.array(labels))
    return model


# =================================================
# =================================================
def recognize(uid, frame):

    # 1️⃣ Check if UID folder exists
    user_dir = os.path.join(FACE_DB_DIR, uid)
    if not os.path.exists(user_dir):
        print("❌ UID folder not found:", uid)
        return False, None, None

    # 2️⃣ Train model ONLY from that UID folder
    model = train_recognizer(uid)
    if model is None:
        print("❌ No training images for UID:", uid)
        return False, None, None

    # 3️⃣ Extract face from current frame
    face, box = extract_face(frame)
    if face is None:
        return False, None, None

    # 4️⃣ Predict
    label, conf = model.predict(face)
    print("CONFIDENCE:", conf)

    # 5️⃣ STRICT MATCH CONDITION
    CONF_THRESHOLD = 60   # strict threshold

    if conf < CONF_THRESHOLD:
        print("✅ FACE MATCH SUCCESS for UID:", uid)
        return True, conf, box
    else:
        print("⛔ FACE NOT MATCHED for UID:", uid)
        return False, conf, box


# =================================================
def check_liveness(cmd, box):
    global FACE_X_REF, FACE_W_REF, NO_FACE_FRAMES

    if box is None:
        NO_FACE_FRAMES += 1
        return False

    NO_FACE_FRAMES = 0
    x, y, w, h = box

    if FACE_X_REF is None:
        FACE_X_REF = x
        FACE_W_REF = w
        return False

    if cmd == "TURN LEFT" and x > FACE_X_REF + 30:
        return True
    if cmd == "TURN RIGHT" and x < FACE_X_REF - 30:
        return True
    if cmd == "MOVE CLOSER" and w > FACE_W_REF + 20:
        return True
    if cmd == "MOVE AWAY" and w < FACE_W_REF - 20:
        return True

    return False


# =================================================
def reset(reason):
    global FACE_ATTEMPTS
    FACE_ATTEMPTS = 0
    global CURRENT_UID, CURRENT_NAME, STATE
    global LIVENESS_CMD, LIVENESS_START
    global FACE_X_REF, FACE_W_REF, NO_FACE_FRAMES
    global ATTENDANCE_RESULT, LAST_ACTION

    print("🔄 RESET:", reason)

    if reason == "LIVENESS OK":
        ATTENDANCE_RESULT = "MARKED"

        send_to_sheet(
            uid=CURRENT_UID,
            name=CURRENT_NAME or "Unknown",
            status=LAST_ACTION
        )

        LAST_ACTION = "LEAVE" if LAST_ACTION == "ENTRY" else "ENTRY"

    else:
        ATTENDANCE_RESULT = "FAILED"

    time.sleep(3)

    # FULL RESET
    CURRENT_UID = None
    CURRENT_NAME = None
    STATE = "IDLE"
    LIVENESS_CMD = None
    LIVENESS_START = None
    FACE_X_REF = None
    FACE_W_REF = None
    NO_FACE_FRAMES = 0
    ATTENDANCE_RESULT = "IDLE"


# =================================================
@app.route("/start")
def start():
    global CURRENT_UID, CURRENT_NAME, STATE, ATTENDANCE_RESULT

    uid = request.args.get("uid")
    if not uid:
        return "NO_UID", 400

    if STATE != "IDLE":
        return "BUSY", 200

    CURRENT_UID = uid.strip()
    CURRENT_NAME = USER_NAMES.get(CURRENT_UID, "Unknown")

    STATE = "FACE_OK"
    ATTENDANCE_RESULT = "PENDING"

    print("🆔 UID:", CURRENT_UID, "| NAME:", CURRENT_NAME)

    return "LOOK_AT_CAMERA", 200


# =================================================
@app.route("/instruction")
def instruction():
    if ATTENDANCE_RESULT == "FAILED":
        return "TIMEOUT", 200
    if ATTENDANCE_RESULT == "MARKED":
        return "ATTENDANCE MARKED", 200

    if STATE == "IDLE":
        return "SCAN CARD", 200
    if STATE == "FACE_OK":
        return "LOOK AT CAMERA", 200
    if STATE == "LIVENESS":
        return LIVENESS_CMD or "WAIT", 200

    return "WAIT", 200


# =================================================
def gen_frames():
    global STATE, LIVENESS_CMD, LIVENESS_START

    while True:
        with lock:
            ret, frame = camera.read()
            if not ret:
                continue

            face, box = extract_face(frame)

            # ---------- FACE ----------
            if STATE == "FACE_OK" and face is not None:
                ok, conf, _ = recognize(CURRENT_UID, frame)
                global FACE_ATTEMPTS
                FACE_ATTEMPTS += 1
                print("FACE ATTEMPT:", FACE_ATTEMPTS)
                if ok:
                    print("✅ FACE MATCHED")
                    FACE_ATTEMPTS = 0

                    LIVENESS_CMD = random.choice([
                        "TURN LEFT",
                        "TURN RIGHT",
                        "MOVE CLOSER",
                        "MOVE AWAY"
                    ])

                    LIVENESS_START = time.time()
                    STATE = "LIVENESS"
            elif FACE_ATTEMPTS >= MAX_FACE_ATTEMPTS:
                print("❌ FACE MATCH FAILED - MAX ATTEMPTS")
                FACE_ATTEMPTS = 0
                reset("FACE NOT MATCHED")
            # ---------- LIVENESS ----------
            if STATE == "LIVENESS":
                if time.time() - LIVENESS_START > LIVENESS_TIMEOUT:
                    reset("TIMEOUT")
                    continue

                if check_liveness(LIVENESS_CMD, box):
                    reset("LIVENESS OK")
                    continue

                cv2.putText(frame, f"DO: {LIVENESS_CMD}",
                            (10, 40), cv2.FONT_HERSHEY_SIMPLEX,
                            1, (0, 0, 255), 2)

            ret, buffer = cv2.imencode('.jpg', frame)
            frame = buffer.tobytes()

        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')


# =================================================
@app.route("/status")
def status():
    return ATTENDANCE_RESULT, 200


@app.route('/video_feed')
def video_feed():
    return Response(gen_frames(),
        mimetype='multipart/x-mixed-replace; boundary=frame')


@app.route("/stream")
def stream():
    return render_template("stream.html")


@app.route("/test")
def test():
    return "SERVER OK", 200


# =================================================
if __name__ == "__main__":
    print("🚀 SERVER STARTED")
    app.run(host="0.0.0.0", port=5000)