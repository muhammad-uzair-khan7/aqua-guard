from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = MODULE_DIR.parent

# The original benchmark files. The copies that came with this module had lost
# zeros in the flow and level readings ("44,04" had become "44, 4").
DATASET_DIR = PROJECT_ROOT / "data" / "raw"

OUTPUT_DIR = MODULE_DIR / "submission_outputs"
NETWORK_FILE = "L-TOWN.inp"

FILES_2018 = {
    "pressure": "2018_SCADA_Pressures.csv",
    "flows": "2018_SCADA_Flows.csv",
    "levels": "2018_SCADA_Levels.csv",
    "demands": "2018_SCADA_Demands.csv",
}

FILES_2019 = {
    "pressure": "2019_SCADA_Pressures.csv",
    "flows": "2019_SCADA_Flows.csv",
    "levels": "2019_SCADA_Levels.csv",
    "demands": "2019_SCADA_Demands.csv",
}

LEAK_FILE_2018 = "2018_Leakages.csv"
LEAK_FILE_2019 = "2019_Leakages.csv"
