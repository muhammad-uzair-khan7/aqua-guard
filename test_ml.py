
import pandas as pd

from ML.anomaly_detector import detect_anomalies


# Dataset folder
DATA = "data/raw/"


# Load SCADA files
pressures = pd.read_csv(
    DATA + "2018_SCADA_Pressures.csv",
    sep=";",
    decimal=","
)

demands = pd.read_csv(
    DATA + "2018_SCADA_Demands.csv",
    sep=";",
    decimal=","
)

flows = pd.read_csv(
    DATA + "2018_SCADA_Flows.csv",
    sep=";",
    decimal=","
)

levels = pd.read_csv(
    DATA + "2018_SCADA_Levels.csv",
    sep=";",
    decimal=","
)


# Merge datasets
scada = pressures.merge(demands, on="Timestamp")
scada = scada.merge(flows, on="Timestamp")
scada = scada.merge(levels, on="Timestamp")


# Rename duplicate sensor columns
scada.rename(columns={
    "n1_x": "pressure_n1",
    "n1_y": "demand_n1",
    "n4_x": "pressure_n4",
    "n4_y": "demand_n4"
}, inplace=True)


# Run anomaly detection on the complete dataset
results = detect_anomalies(scada)


# Keep the original testing period
results = results[
    results.index >= "2018-09-01"
]


# Display results
print("\nAnomaly Detection Results")
print("-------------------------")

print(results["anomaly"].value_counts())

print("\nDetected anomalies:")
print(results[results["anomaly"] == -1])

print("\nTotal anomalies:",
      (results["anomaly"] == -1).sum())
