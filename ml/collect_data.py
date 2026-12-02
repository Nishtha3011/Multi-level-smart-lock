
import csv
import time
import serial
from pathlib import Path
from datetime import datetime

PORT = "COM7"
BAUD_RATE = 115200

output_file = Path(__file__).resolve().parent / "sensor_dataset.csv"

label = input("Enter label (normal or suspicious): ").strip().lower()

if label not in ("normal", "suspicious"):
    raise SystemExit("Enter either normal or suspicious.")

try:
    duration = int(input("Collection duration in seconds (e.g. 30): "))
    if duration <= 0:
        raise ValueError
except ValueError:
    raise SystemExit("Enter a positive whole number of seconds.")

print(f"Connecting to Arduino on {PORT}...")
arduino = serial.Serial(PORT, BAUD_RATE, timeout=1)

try:
    # Arduino may reset when serial opens
    time.sleep(2)
    arduino.reset_input_buffer()

    file_exists = output_file.exists() and output_file.stat().st_size > 0

    with open(output_file, "a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)

        if not file_exists:
            writer.writerow([
                "timestamp", "ax", "ay", "az",
                "gx", "gy", "gz", "label"
            ])

        print(f"Collecting {label} data for {duration} seconds.")
        print("Begin the activity now.")

        end_time = time.time() + duration
        count = 0

        while time.time() < end_time:
            line = arduino.readline().decode(
                "utf-8", errors="ignore"
            ).strip()

            values = line.split(",")

            if len(values) != 6:
                continue

            try:
                readings = [int(value) for value in values]
            except ValueError:
                continue

            writer.writerow([
                datetime.now().isoformat(timespec="milliseconds"),
                *readings,
                label
            ])
            count += 1

    print(f"Saved {count} readings to {output_file}")

finally:
    arduino.close()
