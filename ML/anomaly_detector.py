
import joblib
import pandas as pd

from pathlib import Path
try:
    from .preprocessing import prepare_features
except ImportError:
    from preprocessing import prepare_features


# Locate saved model files
ML_DIR = Path(__file__).resolve().parent

model = joblib.load(ML_DIR / "isolation_forest.pkl")
scaler = joblib.load(ML_DIR / "scaler.pkl")
feature_columns = joblib.load(ML_DIR / "feature_columns.pkl")
sensor_columns = joblib.load(ML_DIR / "sensor_columns.pkl")


def detect_anomalies(data):
    """
    Accept raw SCADA readings and return anomaly predictions.
    """

    # Prepare model features
    X = prepare_features(
        data,
        sensor_columns,
        feature_columns
    )

    if X.empty:
        raise ValueError("Not enough readings to create features.")

    # Apply the original training scaler
    X_scaled = scaler.transform(X)

    # Predict anomalies
    predictions = model.predict(X_scaled)

    # Calculate anomaly scores
    scores = model.decision_function(X_scaled)

    # Prepare results
    results = pd.DataFrame(
        {
            "anomaly": predictions,
            "anomaly_score": scores
        },
        index=X.index
    )

    results["status"] = results["anomaly"].map({
        1: "Normal",
        -1: "Anomaly"
    })

    return results
