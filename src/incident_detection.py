
import pandas as pd


def identify_incidents(risk_frame, config):

    frame = risk_frame.copy()

    frame["Timestamp"] = pd.to_datetime(
        frame["Timestamp"]
    )

    frame = frame.sort_values(
        "Timestamp"
    ).reset_index(drop=True)

    if frame["Timestamp"].duplicated().any():
        raise ValueError("Duplicate timestamps.")

    interval = config["sampling_interval_minutes"]

    minimum_readings = config[
        "minimum_persistent_observations"
    ]

    alert = frame["Alert_Flag"].astype(bool)

    discontinuity = (
        frame["Timestamp"].diff()
        != pd.Timedelta(minutes=interval)
    )

    groups = (
        alert.ne(alert.shift())
        | discontinuity
    ).cumsum()

    frame["Consecutive_Alert_Count"] = (
        frame.groupby(groups).cumcount() + 1
    ).where(alert, 0)

    frame["Persistent_Alert"] = (
        frame["Consecutive_Alert_Count"]
        >= minimum_readings
    ).astype("int8")

    incidents = []

    for _, group in frame[alert].groupby(
        groups[alert]
    ):

        if len(group) < minimum_readings:
            continue

        start = group["Timestamp"].iloc[0]
        end = group["Timestamp"].iloc[-1]

        incidents.append({
            "Incident_ID":
                f"AG-{start:%Y%m%d-%H%M%S}",

            "Start_Time": start,

            "Confirmation_Time":
                group["Timestamp"].iloc[
                    minimum_readings - 1
                ],

            "End_Time": end,

            "Observation_Count": len(group),

            "Duration_Minutes":
                len(group) * interval,

            "Maximum_Risk":
                group["Risk_Score"].max(),

            "Mean_Risk":
                group["Risk_Score"].mean(),

            "Maximum_Predicted_Magnitude":
                group[
                    "Predicted_Leakage_Magnitude"
                ].max(),

            "Status": "Pending"
        })

    incident_columns = [
        "Incident_ID",
        "Start_Time",
        "Confirmation_Time",
        "End_Time",
        "Observation_Count",
        "Duration_Minutes",
        "Maximum_Risk",
        "Mean_Risk",
        "Maximum_Predicted_Magnitude",
        "Status"
    ]

    incident_table = pd.DataFrame(
        incidents,
        columns=incident_columns
    )

    return frame, incident_table
