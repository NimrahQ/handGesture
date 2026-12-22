import cv2
import mediapipe as mp
import math
import os
import threading
import time
from scroll import two_finger_scroll, get_scroll_speed, reset_scroll
from flask import Flask, Response, jsonify, render_template, send_from_directory


BASE_DIR = os.path.dirname(os.path.abspath(__file__))


# =========================================
# MediaPipe
# =========================================

mp_hands = mp.solutions.hands

hands = mp_hands.Hands(
    static_image_mode=False,
    max_num_hands=1,
    min_detection_confidence=0.7,
    min_tracking_confidence=0.7
)

mp_draw = mp.solutions.drawing_utils


# =========================================
# CAMERA
# =========================================
cap = None
camera_lock = threading.Lock()

camera_on = False
# cap = cv2.VideoCapture(0)

# if not cap.isOpened():
#     print("Could not open camera")
#     exit()


# =========================================
# VIDEO
# =========================================

VIDEO_PATH = os.path.join(BASE_DIR, "resources", "crumbled.mp4")

video = cv2.VideoCapture(VIDEO_PATH)

if not video.isOpened():
    print("Could not open video")
    exit()


# Get total number of video frames

total_frames = int(
    video.get(cv2.CAP_PROP_FRAME_COUNT)
)

print("Total video frames:", total_frames)

# Decode every frame once up front. Seeking in the MP4 while the hand moves
# is slow, and made fast gestures lag behind.
video_jpgs = []
while True:
    ok, video_image = video.read()
    if not ok:
        break
    video_jpgs.append(cv2.imencode(".jpg", video_image)[1].tobytes())
video.release()

if not video_jpgs:
    print("Could not read video frames")
    exit()

total_frames = len(video_jpgs)


# =========================================
# CLOSEDNESS
# =========================================

# Fingertip-to-wrist distance divided by knuckle-to-wrist distance.
# It shrinks steadily as a finger curls. Tune these if 0% or 100% is hard to reach.
OPEN_RATIO = 1.80     # at or above this a finger counts as fully open
CLOSED_RATIO = 1.00   # at or below this it counts as fully closed

# (tip, knuckle) for index, middle, ring, pinky
FINGERS = ((8, 5), (12, 9), (16, 13), (20, 17))


def get_closedness(world_landmarks):
    """0.0 = open hand, 1.0 = fist, with every value in between.
    Works for either hand in any orientation."""
    points = [(p.x, p.y, p.z) for p in world_landmarks.landmark]
    wrist = points[0]

    curls = []
    for tip, knuckle in FINGERS:
        ratio = math.dist(points[tip], wrist) / math.dist(points[knuckle], wrist)
        curl = (OPEN_RATIO - ratio) / (OPEN_RATIO - CLOSED_RATIO)
        curls.append(max(0.0, min(1.0, curl)))

    index, middle, ring, pinky = curls

    # Both pairs must curl, so the two-finger scroll gesture (index and
    # middle up) leaves the paper flat however far ring and pinky are folded
    return min((index + middle) / 2, (ring + pinky) / 2)




# def get_angle(a, b):
#     dx = a.x - b.x
#     dy = a.y - b.y

#     angle = math.degrees(math.atan2(dy, dx))

#     print(
#         f"[ANGLE] "
#         f"A=({a.x:.3f}, {a.y:.3f}) "
#         f"B=({b.x:.3f}, {b.y:.3f}) "
#         f"dx={dx:.3f} "
#         f"dy={dy:.3f} "
#         f"angle={angle:.2f}°"
#     )

#     return angle

# def get_closedness(hand_landmarks, hand_label):


#     index_tip = hand_landmarks.landmark[8]
#     index_pip = hand_landmarks.landmark[6]

#     middle_tip = hand_landmarks.landmark[12]
#     middle_pip = hand_landmarks.landmark[10]

#     ring_tip = hand_landmarks.landmark[16]
#     ring_pip = hand_landmarks.landmark[14]

#     pinky_tip = hand_landmarks.landmark[20]
#     pinky_pip = hand_landmarks.landmark[18]

#     thumb = hand_landmarks.landmark[4]

#     angle = get_angle(
#         index_pip,
#         index_tip
#     )
#     print("Index angle:", angle)
#     # =====================================
#     # FINGER CLOSED CHECK
#     # =====================================
    

#     # =====================================
#     # CHECK ALL 4 FINGERS CLOSED
#     # =====================================

#     all_Closed=(
#         index_tip.y > index_pip.y and
#         middle_tip.y > middle_pip.y and
#         ring_tip.y > ring_pip.y and
#         pinky_tip.y > pinky_pip.y
#     )

#     if not all_Closed:
#         return 0.0
#     # =====================================
#     # HAND DIRECTION
#     # =====================================
#     if hand_label == "Left":
#         valid_direction = thumb.x > pinky_tip.x
#     else:
#         valid_direction = thumb.x < pinky_tip.x
#     if valid_direction:
#         return 1.0
#     return 0.0


    

# =========================================
# SHARED STATE (read by the web page)
# =========================================

state_lock = threading.Lock()

state = {
    "closedness": 0.0,
    "frame": 0,
    "total_frames": total_frames,
    "hand": None,
    "scroll": 0.0,
    "camera_jpg": None,
    "video_jpg": None,
}


# =========================================
# MAIN LOOP (runs in a background thread)
# =========================================


def start_camera():

    global cap
    global camera_on


    with camera_lock:
        if camera_on:
            return True

        print("Starting...")
        cap = cv2.VideoCapture(0)

        if not cap.isOpened():
            print("could not ")

            cap = None
            camera_on = False

            return False
        camera_on = True
        print("Camera ON")

        return True


def stop_camera():
        global cap 
        global camera_on 
        with camera_lock: 
            if not camera_on: 
                return
            print("Stopping camera...")
            camera_on = False

            if cap is not None:
                cap.release()
                cap = None
            # Clear camera frame
            with state_lock:
                state["camera_jpg"]= None
                state['closedness'] = 0.0
                state["hand"] = None
                state["scroll"] = 0.0

                print("Camera OFF")


def draw_scroll_box(frame):
    h,w = frame.shape[:2]

    #BOX SIZE

    box_width = int(w * 0.60)
    box_height = int(h * 0.75)

    # Center the box
    x1 = (w - box_width) //2
    y1 = (h-box_height)//2


    x2 = x1 + box_width
    y2 = y1 + box_height

    # Draw rectangular

    cv2.rectangle(
        frame,
        (x1,y1),
        (x2,y2),
        (0,255,0),
        2
    )

    #optional center line
    center_y = (y1+y2) // 2
    cv2.line(
        frame,
        (x1, center_y),
        (x2,center_y),
        (0,255,255),
        1
    )
    return x1,y1,x2,y2



scroll_active = [False]


def processing_loop():

    frame_count = 0

    # Persist across frames so the smoothing and hand-lost hold work
    results = None
    closedness = 0.0
    target_closedness = 0.0
    hand_label = None

    missed = 0

    while True:

        try:

            # =====================================
            # GET CAMERA FRAME
            # =====================================

            with camera_lock:
                current_cap = cap if camera_on else None

                # Read under the lock so stop_camera() can't release
                # the capture while we are inside read()
                if current_cap is not None:
                    success, frame = current_cap.read()
                else:
                    success, frame = False, None

            if not success:
                if current_cap is None:
                    # Camera was turned off: forget stale detections
                    results = None
                    closedness = 0.0
                    target_closedness = 0.0
                    hand_label = None
                    frame_count = 0
                time.sleep(0.03)
                continue

            frame_count += 1

            # Mirror webcam
            frame = cv2.flip(frame, 1)

            # =====================================
            # MEDIAPIPE (every frame, so fast gestures are followed)
            # =====================================

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = hands.process(rgb)

            if results and results.multi_hand_landmarks:
                missed = 0
                hand_label = results.multi_handedness[0].classification[0].label

                target_closedness = get_closedness(
                    results.multi_hand_world_landmarks[0]
                )
            else:
                # A fast hand blurs and is lost for a few frames. Hold the
                # last value instead of snapping the paper open.
                missed += 1
                if missed > 8:
                    target_closedness = 0.0
                    hand_label = None

            # Small changes are smoothed, big (fast) changes follow at once
            change = target_closedness - closedness
            closedness += change * min(1.0, 0.35 + 2 * abs(change))

            # =====================================
            # DRAW + TWO-FINGER SCROLL
            # =====================================

            if results and results.multi_hand_landmarks:

                hand_landmarks = results.multi_hand_landmarks[0]

                mp_draw.draw_landmarks(
                    frame,
                    hand_landmarks,
                    mp_hands.HAND_CONNECTIONS
                )

                h, w = frame.shape[:2]

                box_width = int(w * 0.60)
                box_height = int(h * 0.75)

                y1 = (h - box_height) // 2
                y2 = y1 + box_height

                scroll_active[0] = two_finger_scroll(
                    hand_landmarks,
                    y1,
                    y2,
                    h
                )

                if scroll_active[0]:
                    draw_scroll_box(frame)

            else:
                reset_scroll()

            # =====================================
            # CONVERT HAND POSITION TO VIDEO FRAME
            # =====================================

            target_frame = max(
                0,
                min(total_frames - 1, int(closedness * (total_frames - 1)))
            )

            # =====================================
            # SEND FRAMES TO THE WEB PAGE
            # =====================================

            ok_cam, camera_jpg = cv2.imencode(".jpg", frame)

            if not ok_cam:
                continue

            with state_lock:
                # stop_camera() may have cleared state while we worked
                if camera_on:
                    state["closedness"] = float(closedness)
                    state["frame"] = target_frame
                    state["hand"] = hand_label
                    state["scroll"] = get_scroll_speed()
                    state["camera_jpg"] = camera_jpg.tobytes()
                    state["video_jpg"] = video_jpgs[target_frame]

        except Exception as e:
            # Never let the worker thread die; a dead thread = frozen camera
            print("processing_loop error:", repr(e))
            time.sleep(0.1)


# =========================================
# WEB UI
# =========================================

app = Flask(__name__)

# Pick up edits to templates/index.html without restarting
app.config["TEMPLATES_AUTO_RELOAD"] = True


def mjpeg_stream(key):

    while True:

        with state_lock:
            jpg = state[key]

        if jpg is not None:
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
            )

        time.sleep(1 / 30)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/video_feed")
def video_feed():
    return Response(
        mjpeg_stream("video_jpg"),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )


@app.route("/camera_view")
def camera_view():
    return render_template("camera.html")


@app.route("/camera_feed")
def camera_feed():
    return Response(
        mjpeg_stream("camera_jpg"),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )
@app.route("/start_camera")
def start_camera_route():

    if start_camera():
        return jsonify(status="camera_on")

    return jsonify(status="error"), 500


@app.route("/stop_camera")
def stop_camera_route():

    stop_camera()

    return jsonify(status="camera_off")

@app.route("/hand")
def hand():
    with state_lock:
        return jsonify(
            closedness=state["closedness"],
            frame=state["frame"],
            total_frames=state["total_frames"],
            hand=state["hand"],
            scroll=state["scroll"],
        )


@app.route("/resources/<path:filename>")
def resources(filename):
    return send_from_directory(os.path.join(BASE_DIR, "resources"), filename)

POSTER_JPG = video_jpgs[0]


# with your other routes
@app.route("/poster")
def poster():
    return Response(POSTER_JPG, mimetype="image/jpeg")
# =========================================
# START
# =========================================

if __name__ == "__main__":

    threading.Thread(target=processing_loop, daemon=True).start()

    print("Open http://127.0.0.1:5000 in your browser")

    try:
        app.run(host="127.0.0.1", port=5000, threaded=True, use_reloader=False)

    finally:

        # =========================================
        # CLEANUP
        # =========================================
        if cap is not None:

            cap.release()

            hands.close()
