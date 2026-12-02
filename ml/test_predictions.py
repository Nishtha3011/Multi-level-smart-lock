
import time
from pathlib import Path

import joblib
import pandas as pd
import serial

PORT = "COM7"
BAUD_RATE = 115200
FEATURES = ["ax", "ay", "az", "gx", "gy", "gz"]

model_path = Path(__file__).resolve().parent / "movement_model.joblib"
model = joblib.load(model_path)

arduino = serial.Serial(PORT, BAUD_RATE, timeout=1)

try:
    time.sleep(2)
    arduino.reset_input_buffer()

    normal_count = 0
    suspicious_count = 0
    total = 0

    print("Keep the MPU-6050 completely still for 30 seconds.")

    end_time = time.time() + 30

    while time.time() < end_time:
        line = arduino.readline().decode(
            "utf-8", errors="ignore"
        ).strip()

        values = line.split(",")

        if len(values) != 6:
            continue

        try:
            readings = [int(v) for v in values]
        except ValueError:
            continue

        sample = pd.DataFrame([readings], columns=FEATURES)
        prediction = str(model.predict(sample)[0])

        if prediction == "normal":
            normal_count += 1
        else:
            suspicious_count += 1

        total += 1

    print("\nResults with sensor still:")
    print("Total readings:", total)
    print("Normal predictions:", normal_count)
    print("Suspicious predictions:", suspicious_count)

finally:
    arduino.close()
