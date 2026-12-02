import os
import csv
import time
from datetime import datetime
from collections import deque

import cv2
import serial
import joblib
import pandas as pd


# ==========================================
# CONFIGURATION
# ==========================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

MODEL_PATH = os.path.join(BASE_DIR, "movement_model.joblib")
SNAPSHOT_DIR = os.path.join(BASE_DIR, "ml_snapshots")
LOG_PATH = os.path.join(BASE_DIR, "ml_event_log.csv")

SERIAL_PORT = "COM7"       # Change this to your Arduino Uno port
BAUD_RATE = 115200

CAMERA_INDEX = 0

WINDOW_SIZE = 8
SUSPICIOUS_THRESHOLD = 5

# Prevent repeated snapshots for one continuous alert
ALERT_COOLDOWN = 5

FEATURES = ["ax", "ay", "az", "gx", "gy", "gz"]

# ---- Terminal output control ----
# Set to True only when debugging; prints every sensor/ML sample
VERBOSE = False
# Print one compact status line this often (seconds). 0 = never.
STATUS_INTERVAL = 10

# ---- Stillness gate ----
# If the sensor values barely change between two readings, the lock is not
# moving, so the model's "suspicious" answer is ignored for that reading.
# Raw units: accelerometer 16384 = 1 g, gyroscope 131 = 1 degree/second.
STILL_GATE = True
ACCEL_DELTA_MIN = 1500   # total change in ax+ay+az between readings
GYRO_DELTA_MIN = 600     # total change in gx+gy+gz between readings

# Friendly text for each Arduino event
EVENT_TEXT = {
    "MPU6050_READY": "MPU6050 started",
    "MPU6050_ERROR": "MPU6050 NOT found - check wiring",
    "RFID_READER_READY": "RFID reader started",
    "RFID_READER_CHECK_WIRING": "RFID reader NOT found - check wiring",
    "SMART_LOCK_READY": "Smart lock ready",
    "RFID_SCANNING": "Scanning for card...",
    "RFID_READ_FAILED": "Card read failed, try again",
    "RFID_AUTHORIZED": "Card authorized",
    "RFID_UNAUTHORIZED": "Card NOT authorized",
    "OTP_REQUESTED": "OTP requested",
    "OTP_SMS_SENT": "OTP SMS sent - check your phone",
    "OTP_CHARACTER_ENTERED": "Key entered",
    "OTP_ENTRY_CLEARED": "OTP entry cleared",
    "OTP_INCOMPLETE": "OTP incomplete (need 6 characters)",
    "OTP_SUBMITTED": "OTP submitted, verifying...",
    "OTP_ENTRY_TIMEOUT": "OTP entry timed out",
    "ACCESS_GRANTED": "ACCESS GRANTED - door open",
    "ACCESS_DENIED": "ACCESS DENIED",
    "DOOR_RELOCKED": "Door relocked",
}


# ==========================================
# INITIALIZATION
# ==========================================

os.makedirs(SNAPSHOT_DIR, exist_ok=True)


def initialize_log():
    """Create the event log if it doesn't exist."""
    if not os.path.exists(LOG_PATH):
        with open(LOG_PATH, "w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow([
                "timestamp",
                "event",
                "prediction",
                "snapshot"
            ])


def log_event(event, prediction="", snapshot=""):
    """Save events and alerts to CSV."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with open(LOG_PATH, "a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow([
            timestamp,
            event,
            prediction,
            snapshot
        ])


def say(tag, message):
    """Print one timestamped terminal line."""
    print(f"[{datetime.now().strftime('%H:%M:%S')}] [{tag}] {message}")


def capture_snapshot(camera, prediction):
    """Capture a webcam image and return its saved path."""
    if camera is None or not camera.isOpened():
        say("WARNING", "Webcam is not available.")
        return ""

    success, frame = camera.read()

    if not success:
        say("WARNING", "Could not capture webcam image.")
        return ""

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    filename = f"ml_{prediction}_{timestamp}.jpg"
    filepath = os.path.join(SNAPSHOT_DIR, filename)

    if cv2.imwrite(filepath, frame):
        say("CAMERA", f"Snapshot saved: {filepath}")
        return filepath

    say("WARNING", "Failed to save snapshot.")
    return ""


def handle_event(parts):
    """Show an Arduino EVENT line in a readable form and log it."""
    name = parts[1] if len(parts) > 1 else ""
    extra = ",".join(parts[2:]) if len(parts) > 2 else ""

    log_event(",".join(parts[1:]))

    # RFID_UID,24 5F 28 02 -> show the card ID
    if name == "RFID_UID":
        say("RFID", f"Card detected, UID: {extra}")
        return

    text = EVENT_TEXT.get(name, name)
    if extra:
        text = f"{text} ({extra})"

    tag = "ALERT" if name in ("ACCESS_DENIED", "RFID_UNAUTHORIZED") else "LOCK"
    say(tag, text)


# ==========================================
# MAIN PROGRAM
# ==========================================

def main():
    initialize_log()

    # Load the existing trained model; no retraining
    if not os.path.exists(MODEL_PATH):
        say("ERROR", f"Model file not found: {MODEL_PATH}")
        return

    try:
        model = joblib.load(MODEL_PATH)
    except Exception as error:
        say("ERROR", f"Could not load model: {error}")
        return

    say("SYSTEM", "ML model loaded successfully.")
    say("ML", f"Model classes: {list(getattr(model, 'classes_', []))}")

    # Open webcam
    camera = cv2.VideoCapture(CAMERA_INDEX)

    if camera.isOpened():
        say("CAMERA", "Webcam ready.")
    else:
        say("WARNING", "Webcam could not be opened.")
        camera.release()
        camera = None

    # Connect to Arduino
    ser = None

    try:
        ser = serial.Serial(
            SERIAL_PORT,
            BAUD_RATE,
            timeout=1
        )

        time.sleep(2)
        ser.reset_input_buffer()

        say("SYSTEM", f"Connected to Arduino on {SERIAL_PORT}.")
        say("SYSTEM", "Monitoring. Press Ctrl+C to stop.")

        # Keep recent predictions for alert confirmation
        prediction_window = deque(maxlen=WINDOW_SIZE)

        last_alert_time = 0
        alert_active = False

        last_status_time = time.time()
        last_prediction = "-"
        sample_count = 0
        previous_values = None

        while True:
            line = ser.readline().decode(
                "utf-8",
                errors="ignore"
            ).strip()

            # Periodic one-line status instead of a flood of samples
            if (
                STATUS_INTERVAL
                and time.time() - last_status_time >= STATUS_INTERVAL
            ):
                say(
                    "STATUS",
                    f"Monitoring OK | samples: {sample_count} | "
                    f"last prediction: {last_prediction} | "
                    f"suspicious in window: {sum(prediction_window)}/{WINDOW_SIZE}"
                )
                last_status_time = time.time()

            if not line:
                continue

            parts = line.split(",")

            # ----------------------------------
            # Arduino system events
            # ----------------------------------
            if parts[0] == "EVENT":
                handle_event(parts)
                continue

            # ----------------------------------
            # MPU6050 sensor readings
            # Expected:
            # SENSOR,ax,ay,az,gx,gy,gz
            # ----------------------------------
            if parts[0] != "SENSOR":
                say("SERIAL", line)
                continue

            if len(parts) != 7:
                if VERBOSE:
                    say("WARNING", f"Invalid sensor line: {line}")
                continue

            try:
                values = [
                    int(value.strip())
                    for value in parts[1:7]
                ]
            except ValueError:
                if VERBOSE:
                    say("WARNING", f"Invalid sensor values: {line}")
                continue

            sample_count += 1

            # How much did the readings change since the last one?
            if previous_values is None:
                accel_delta = gyro_delta = 0
            else:
                accel_delta = sum(
                    abs(values[i] - previous_values[i]) for i in range(3)
                )
                gyro_delta = sum(
                    abs(values[i] - previous_values[i]) for i in range(3, 6)
                )
            previous_values = values

            is_still = (
                STILL_GATE
                and accel_delta < ACCEL_DELTA_MIN
                and gyro_delta < GYRO_DELTA_MIN
            )

            if VERBOSE:
                say(
                    "SENSOR",
                    f"{values} | accel change {accel_delta}, "
                    f"gyro change {gyro_delta}, still={is_still}"
                )

            # ----------------------------------
            # ML prediction
            # ----------------------------------
            try:
                # Match the feature names used during training
                sample = pd.DataFrame(
                    [values],
                    columns=FEATURES
                )

                prediction = model.predict(sample)[0]
                prediction = str(prediction).strip().lower()

            except Exception as error:
                say("ML ERROR", f"Prediction failed: {error}")
                continue

            last_prediction = prediction

            if VERBOSE:
                say("ML", f"Prediction: {prediction}")

            # Accept the labels used by the training dataset, but only
            # count it when the sensor is actually moving
            if (
                prediction in ("suspicious", "abnormal", "1", "true")
                and not is_still
            ):
                prediction_window.append(1)
            else:
                prediction_window.append(0)

            suspicious_count = sum(prediction_window)

            # ----------------------------------
            # Confirm suspicious movement
            # ----------------------------------
            if len(prediction_window) == WINDOW_SIZE:
                suspicious = (
                    suspicious_count >= SUSPICIOUS_THRESHOLD
                )

                if suspicious:
                    current_time = time.time()

                    # Only print/log/snapshot when the alert starts,
                    # or again after the cooldown, not on every sample
                    if (
                        not alert_active
                        or current_time - last_alert_time >= ALERT_COOLDOWN
                    ):
                        say(
                            "ALERT",
                            f"Suspicious movement detected "
                            f"({suspicious_count}/{WINDOW_SIZE})!"
                        )

                        snapshot_path = capture_snapshot(
                            camera,
                            "suspicious"
                        )

                        log_event(
                            "ML_SUSPICIOUS_MOVEMENT",
                            prediction=f"{suspicious_count}/{WINDOW_SIZE}",
                            snapshot=snapshot_path
                        )

                        last_alert_time = current_time

                    alert_active = True

                else:
                    if alert_active:
                        say("ML", "Movement returned to normal.")

                    alert_active = False

    except serial.SerialException as error:
        say("SERIAL ERROR", str(error))
        print(
            "[TIP] Check the COM port, USB connection, "
            "baud rate, and Serial Monitor."
        )

    except KeyboardInterrupt:
        print("\n[SYSTEM] Stopping program...")

    finally:
        if ser is not None and ser.is_open:
            ser.close()

        if camera is not None:
            camera.release()

        cv2.destroyAllWindows()
        print("[SYSTEM] Serial port and webcam closed.")


if __name__ == "__main__":
    main()