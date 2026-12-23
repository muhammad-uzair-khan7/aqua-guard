import pandas as pd
import numpy as np

LAG_STEPS = [1, 3, 6, 12]
ROLLING_WINDOWS = [3, 6, 12]
CHANGE_STEPS = [1, 3, 6]
RAW_SENSOR_COLUMNS = ['pressures_n1', 'pressures_n4', 'pressures_n31', 'pressures_n54', 'pressures_n105', 'pressures_n114', 'pressures_n163', 'pressures_n188', 'pressures_n215', 'pressures_n229', 'pressures_n288', 'pressures_n296', 'pressures_n332', 'pressures_n342', 'pressures_n410', 'pressures_n415', 'pressures_n429', 'pressures_n458', 'pressures_n469', 'pressures_n495', 'pressures_n506', 'pressures_n516', 'pressures_n519', 'pressures_n549', 'pressures_n613', 'pressures_n636', 'pressures_n644', 'pressures_n679', 'pressures_n722', 'pressures_n726', 'pressures_n740', 'pressures_n752', 'pressures_n769', 'flows_p227', 'flows_p235', 'flows_PUMP_1', 'levels_T1']
WARMUP_ROWS = 12

def create_temporal_features(timestamps):

    timestamps = pd.Series(timestamps).reset_index(drop=True)

    features = pd.DataFrame(index=timestamps.index)

    features["Hour"] = timestamps.dt.hour
    features["Minute"] = timestamps.dt.minute
    features["Day_Of_Week"] = timestamps.dt.dayofweek
    features["Month"] = timestamps.dt.month

    features["Is_Weekend"] = (
        timestamps.dt.dayofweek >= 5
    ).astype("int8")

    minute_of_day = (
        timestamps.dt.hour * 60
        + timestamps.dt.minute
    )

    features["Time_Sin"] = np.sin(
        2 * np.pi * minute_of_day / 1440
    )

    features["Time_Cos"] = np.cos(
        2 * np.pi * minute_of_day / 1440
    )

    features["Weekday_Sin"] = np.sin(
        2 * np.pi * timestamps.dt.dayofweek / 7
    )

    features["Weekday_Cos"] = np.cos(
        2 * np.pi * timestamps.dt.dayofweek / 7
    )

    return features


def create_lag_features(df, columns):

    generated = {}

    for column in columns:

        for lag in LAG_STEPS:

            feature_name = f"{column}_Lag_{lag}"

            generated[feature_name] = (
                df[column].shift(lag)
            )

    return pd.DataFrame(
        generated,
        index=df.index
    )


def create_rolling_features(df, columns):

    generated = {}

    for column in columns:

        historical = df[column].shift(1)

        for window in ROLLING_WINDOWS:

            rolling = historical.rolling(
                window=window,
                min_periods=window
            )

            generated[
                f"{column}_Rolling_Mean_{window}"
            ] = rolling.mean()

            generated[
                f"{column}_Rolling_STD_{window}"
            ] = rolling.std(ddof=0)

    return pd.DataFrame(
        generated,
        index=df.index
    )


def create_change_features(df, columns):

    generated = {}

    for column in columns:

        for step in CHANGE_STEPS:

            generated[
                f"{column}_Change_{step}"
            ] = df[column].diff(periods=step)

    return pd.DataFrame(
        generated,
        index=df.index
    )


def create_network_features(df):

    pressure_columns = [
        col for col in df.columns
        if col.startswith("pressures_")
    ]

    flow_columns = [
        col for col in df.columns
        if col.startswith("flows_")
    ]

    level_columns = [
        col for col in df.columns
        if col.startswith("levels_")
    ]

    assert len(pressure_columns) == 33
    assert len(flow_columns) == 3
    assert len(level_columns) == 1

    pressures = df[pressure_columns]
    flows = df[flow_columns]

    features = pd.DataFrame(index=df.index)

    features["Network_Pressure_Mean"] = (
        pressures.mean(axis=1)
    )

    features["Network_Pressure_Min"] = (
        pressures.min(axis=1)
    )

    features["Network_Pressure_Max"] = (
        pressures.max(axis=1)
    )

    features["Network_Pressure_STD"] = (
        pressures.std(axis=1, ddof=0)
    )

    features["Network_Pressure_Range"] = (
        pressures.max(axis=1)
        - pressures.min(axis=1)
    )

    features["Network_Flow_Sensor_Sum"] = (
        flows.sum(axis=1)
    )

    features["Network_Flow_Mean"] = (
        flows.mean(axis=1)
    )

    features["Network_Flow_STD"] = (
        flows.std(axis=1, ddof=0)
    )

    features["Tank_Level_Change"] = (
        df[level_columns[0]].diff()
    )

    return features




def build_features(sensor_frame):

    required = ["Timestamp"] + RAW_SENSOR_COLUMNS

    missing = [
        column for column in required
        if column not in sensor_frame.columns
    ]

    if missing:
        raise ValueError(
            f"Missing sensor columns: {missing}"
        )

    frame = sensor_frame[required].copy()

    frame["Timestamp"] = pd.to_datetime(
        frame["Timestamp"],
        errors="raise"
    )

    frame = frame.sort_values(
        "Timestamp"
    ).reset_index(drop=True)

    if frame["Timestamp"].duplicated().any():
        raise ValueError("Duplicate timestamps detected.")

    if len(frame) <= WARMUP_ROWS:
        raise ValueError(
            "At least 13 observations are required."
        )

    intervals = frame["Timestamp"].diff().dropna()

    if not intervals.eq(
        pd.Timedelta(minutes=5)
    ).all():
        raise ValueError(
            "Input must contain consecutive five-minute readings."
        )

    for column in RAW_SENSOR_COLUMNS:
        frame[column] = pd.to_numeric(
            frame[column],
            errors="raise"
        )

    if not np.isfinite(
        frame[RAW_SENSOR_COLUMNS].to_numpy()
    ).all():
        raise ValueError(
            "Missing or infinite sensor values."
        )

    feature_groups = [
        frame[RAW_SENSOR_COLUMNS],
        create_temporal_features(frame["Timestamp"]),
        create_lag_features(frame, RAW_SENSOR_COLUMNS),
        create_rolling_features(frame, RAW_SENSOR_COLUMNS),
        create_change_features(frame, RAW_SENSOR_COLUMNS),
        create_network_features(frame)
    ]

    features = pd.concat(
        [frame[["Timestamp"]]] + feature_groups,
        axis=1
    )

    features = features.iloc[
        WARMUP_ROWS:
    ].reset_index(drop=True)

    if features.shape[1] != 537:
        raise ValueError("Unexpected feature count.")

    if not np.isfinite(
        features.drop(columns="Timestamp").to_numpy()
    ).all():
        raise ValueError("Invalid engineered features.")

    return features
