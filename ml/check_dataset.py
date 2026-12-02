
import pandas as pd
from pathlib import Path

file_path = Path(__file__).resolve().parent / "sensor_dataset.csv"
df = pd.read_csv(file_path)

print("Dataset shape:", df.shape)
print("\nReadings per label:")
print(df["label"].value_counts())

print("\nMissing values:")
print(df.isnull().sum())

print("\nFirst five rows:")
print(df.head())
