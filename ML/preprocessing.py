
import pandas as pd
import numpy as np


def prepare_features(data, sensor_columns, feature_columns):
    """
    Convert raw SCADA sensor readings into the exact
    feature structure expected by the trained model.
    """

    df = data.copy()

    # Ensure Timestamp is datetime
    if "Timestamp" in df.columns:
        df["Timestamp"] = pd.to_datetime(df["Timestamp"])
        df = df.set_index("Timestamp")

    # Sort chronologically
    df = df.sort_index()

    # Check required sensor columns
    missing = [
        col for col in sensor_columns
        if col not in df.columns
    ]

    if missing:
        raise ValueError(f"Missing sensor columns: {missing}")

    # Time-based features
    df["hour"] = df.index.hour
    df["day_of_week"] = df.index.dayofweek

    df["hour_sin"] = np.sin(
        2 * np.pi * df["hour"] / 24
    )

    df["hour_cos"] = np.cos(
        2 * np.pi * df["hour"] / 24
    )

    df["day_sin"] = np.sin(
        2 * np.pi * df["day_of_week"] / 7
    )

    df["day_cos"] = np.cos(
        2 * np.pi * df["day_of_week"] / 7
    )

    # Recreate rolling mean features
    rolling_features = pd.DataFrame({
    f"{sensor}_rolling_mean":
        df[sensor].rolling(window=12).mean()
    for sensor in sensor_columns
    }, index=df.index)

    df = pd.concat(
        [df, rolling_features],
        axis=1
)

    # Select exact training feature order
    X = df[feature_columns].copy()

    # Remove rows with incomplete rolling windows
    X = X.dropna()

    return X
