"""Turns the raw L-Town files into the scored tables the application reads.

Column names used everywhere in the application are ``pressure_n54``,
``demand_n1``, ``flow_p227`` and ``level_T1``. The two adapters below translate
them into the names each trained model expects.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from utils.constants import PROCESSED_DIR, PROJECT_ROOT, RAW_DIR

SOURCES = {
    "pressure": "SCADA_Pressures",
    "demand": "SCADA_Demands",
    "flow": "SCADA_Flows",
    "level": "SCADA_Levels",
}
RISK_PREFIX = {"pressure": "pressures", "flow": "flows", "level": "levels"}


def raw_files(year: int) -> list[Path]:
    names = [*SOURCES.values(), "Leakages"]
    return [RAW_DIR / f"{year}_{name}.csv" for name in names]


def read_raw(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, sep=";", decimal=",", parse_dates=["Timestamp"])
    return frame.set_index("Timestamp").sort_index()


def load_raw_telemetry(year: int) -> pd.DataFrame:
    parts = []
    for prefix, name in SOURCES.items():
        path = RAW_DIR / f"{year}_{name}.csv"
        if not path.is_file():
            raise FileNotFoundError(f"Missing data file: {path}")
        parts.append(read_raw(path).add_prefix(f"{prefix}_"))
    index = parts[0].index
    if any(not part.index.equals(index) for part in parts):
        raise ValueError(f"The {year} SCADA files do not share the same timestamps.")
    telemetry = pd.concat(parts, axis=1)
    if telemetry.isna().any().any():
        raise ValueError(f"The {year} SCADA files contain missing readings.")
    return telemetry


# --------------------------------------------------------------------------
# Adapters
# --------------------------------------------------------------------------
@lru_cache(maxsize=1)
def anomaly_column_map() -> dict[str, str]:
    """Maps each Isolation Forest input name to the application's column name."""
    pressure_nodes = {
        c.split("_", 1)[1] for c in _risk_columns() if c.startswith("pressures_")
    }
    mapping = {}
    for name in joblib.load(PROJECT_ROOT / "ML" / "sensor_columns.pkl"):
        if name == "T1":
            mapping[name] = "level_T1"
        elif name in ("p227", "p235", "PUMP_1"):
            mapping[name] = f"flow_{name}"
        elif name.startswith(("pressure_", "demand_")):
            mapping[name] = name
        elif name.endswith("_x"):
            mapping[name] = f"pressure_{name[:-2]}"
        elif name.endswith("_y"):
            mapping[name] = f"demand_{name[:-2]}"
        elif name in pressure_nodes:
            mapping[name] = f"pressure_{name}"
        else:
            mapping[name] = f"demand_{name}"
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Two model inputs map to the same sensor.")
    return mapping


def to_anomaly_input(telemetry: pd.DataFrame) -> pd.DataFrame:
    mapping = anomaly_column_map()
    frame = telemetry[list(mapping.values())].copy()
    frame.columns = list(mapping)
    return frame.rename_axis("Timestamp")


def _import_risk_package():
    src = str(PROJECT_ROOT / "src")
    if src not in sys.path:
        sys.path.append(src)
    import feature_engineering
    import integration

    return feature_engineering, integration


@lru_cache(maxsize=1)
def _risk_columns() -> tuple[str, ...]:
    return tuple(_import_risk_package()[0].RAW_SENSOR_COLUMNS)


def to_risk_input(telemetry: pd.DataFrame) -> pd.DataFrame:
    reverse = {v: k for k, v in RISK_PREFIX.items()}
    source = {}
    for column in _risk_columns():
        prefix, element = column.split("_", 1)
        source[column] = f"{reverse[prefix]}_{element}"
    frame = telemetry[list(source.values())].copy()
    frame.columns = list(source)
    return frame.rename_axis("Timestamp").reset_index()


@lru_cache(maxsize=1)
def risk_pipeline():
    return _import_risk_package()[1].AquaGuardPipeline(PROJECT_ROOT)


def score_anomalies(telemetry: pd.DataFrame) -> pd.DataFrame:
    """Isolation Forest result for every reading with a full hour of history."""
    from ML.anomaly_detector import detect_anomalies

    result = detect_anomalies(to_anomaly_input(telemetry))
    return pd.DataFrame(
        {"is_anomaly": result["anomaly"].eq(-1), "anomaly_score": result["anomaly_score"]}
    )


def score_risk(telemetry: pd.DataFrame) -> pd.DataFrame:
    """Leakage-risk result for every reading with a full hour of history."""
    result = risk_pipeline().run(to_risk_input(telemetry))["observations"]
    return result.set_index("Timestamp")


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------
def processed_path(year: int, name: str) -> Path:
    return PROCESSED_DIR / f"{year}_{name}.parquet"


def is_built(year: int) -> bool:
    return all(processed_path(year, n).is_file() for n in ("telemetry", "scores", "leaks"))


def build_year(year: int) -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    telemetry = load_raw_telemetry(year)
    scores = score_anomalies(telemetry).join(score_risk(telemetry), how="inner")
    leaks = read_raw(RAW_DIR / f"{year}_Leakages.csv")
    leaks.to_parquet(processed_path(year, "leaks"))
    scores.to_parquet(processed_path(year, "scores"))
    telemetry.to_parquet(processed_path(year, "telemetry"))
