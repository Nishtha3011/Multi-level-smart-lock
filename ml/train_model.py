
import pandas as pd
from pathlib import Path
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
import joblib

# Locate the dataset in the same folder as this script
BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "sensor_dataset.csv"
MODEL_FILE = BASE_DIR / "movement_model.joblib"

# 1. Load dataset
df = pd.read_csv(DATA_FILE)

print("Dataset shape:", df.shape)
print("\nSamples per label:")
print(df["label"].value_counts())

# 2. Select sensor inputs and target labels
features = ["ax", "ay", "az", "gx", "gy", "gz"]
X = df[features]
y = df["label"]

# 3. Split into training (80%) and test (20%)
X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=0.2,
    random_state=42,
    stratify=y
)

print("\nTraining samples:", len(X_train))
print("Testing samples:", len(X_test))

# 4. Train the Random Forest
model = RandomForestClassifier(
    n_estimators=100,
    random_state=42,
    class_weight="balanced"
)

model.fit(X_train, y_train)

# 5. Evaluate on test data
predictions = model.predict(X_test)

print("\nTest accuracy:", round(accuracy_score(y_test, predictions), 4))
print("\nClassification report:")
print(classification_report(y_test, predictions, zero_division=0))

print("Confusion matrix (label order: normal, suspicious):")
print(confusion_matrix(
    y_test,
    predictions,
    labels=["normal", "suspicious"]
))

# 6. Save the trained model
joblib.dump(model, MODEL_FILE)
print(f"\nModel saved to: {MODEL_FILE}")
