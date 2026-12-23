import pandas as pd
from pathlib import Path

data_dir = Path("data/raw")

files = {
    "pressure": "2018_SCADA_Pressures.csv",
    "demand": "2018_SCADA_Demands.csv",
    "flow": "2018_SCADA_Flows.csv",
    "water_level": "2018_SCADA_Levels.csv"
}

for sensor_type, filename in files.items():
    df = pd.read_csv(data_dir / filename, sep=";", decimal=",")
    columns = [c for c in df.columns if c != "Timestamp"]

    print(f"\n{sensor_type.upper()}: {len(columns)}")
    print(columns)