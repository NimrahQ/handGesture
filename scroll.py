# Two-finger scroll gesture. The web page does the scrolling itself, using
# get_scroll_speed(), so no window focus or mouse click is needed.

# Smoothing state / tuning
smooth_y = None
velocity = 0.0

POSITION_SMOOTHING = 0.35   # 0..1, lower = smoother fingertip tracking
VELOCITY_SMOOTHING = 0.15   # 0..1, lower = gentler speed up / slow down
DEAD_ZONE = 0.15            # fraction of box half-height around the middle


def reset_scroll():
    global smooth_y, velocity
    smooth_y = None
    velocity = 0.0


def get_scroll_speed():
    """-1..1, positive scrolls up."""
    return velocity


def two_finger_scroll(hand_landmarks, box_y1, box_y2, frame_height):
    global smooth_y, velocity

    lm = hand_landmarks.landmark

    # =========================================
    # INDEX + MIDDLE UP
    # =========================================

    index_up = lm[8].y < lm[6].y
    middle_up = lm[12].y < lm[10].y

    # =========================================
    # RING + PINKY DOWN
    # =========================================

    ring_down = lm[16].y > lm[14].y
    pinky_down = lm[20].y > lm[18].y

    # =========================================
    # ONLY TWO-FINGER GESTURE
    # =========================================

    if not (
        index_up
        and middle_up
        and ring_down
        and pinky_down
    ):
        reset_scroll()
        return False

    # =========================================
    # FINGER POSITION
    # =========================================

    # Use index + middle fingertips
    finger_y = (lm[8].y + lm[12].y) / 2

    # =========================================
    # BOX
    # =========================================

    box_top = box_y1 / frame_height
    box_bottom = box_y2 / frame_height

    # =========================================
    # CHECK FINGERS INSIDE BOX
    # =========================================

    if not (box_top <= finger_y <= box_bottom):
        reset_scroll()
        return True

    # =========================================
    # MIDDLE LINE
    # =========================================

    box_middle = (box_top + box_bottom) / 2

    # =========================================
    # AUTOMATIC SCROLL
    # =========================================

    # Smooth the raw fingertip position to remove camera jitter
    if smooth_y is None:
        smooth_y = finger_y
    else:
        smooth_y += (finger_y - smooth_y) * POSITION_SMOOTHING

    # Offset from the middle line: -1 (top edge) .. +1 (bottom edge)
    half = (box_bottom - box_top) / 2
    offset = max(-1.0, min(1.0, (smooth_y - box_middle) / half))

    # Dead zone around the middle line, then speed grows with distance
    if abs(offset) < DEAD_ZONE:
        target = 0.0
    else:
        sign = 1 if offset > 0 else -1
        target = sign * (abs(offset) - DEAD_ZONE) / (1 - DEAD_ZONE)

    # Ease current speed toward the target (acceleration / deceleration)
    velocity += (target - velocity) * VELOCITY_SMOOTHING

    # Lower half scrolls up (positive), upper half scrolls down (negative)
    return True
