"""Read-only access to one benchmark year, for the pages."""
from __future__ import annotations

from typing import Any

import pandas as pd

from services.network_service import leak_events, sensor_table
from services.pipeline import processed_path
from utils.constants import ANOMALY_TEST_START, HISTORICAL_BADGE, TIMESTAMP_FORMAT

EPISODE_GAP = pd.Timedelta(hours=24)


def group_episodes(active: pd.Series, gap: pd.Timedelta = EPISODE_GAP) -> pd.DataFrame:
    """Joins flagged readings that are no more than ``gap`` apart."""
    times = active.index[active.astype(bool)].to_series()
    if times.empty:
        return pd.DataFrame(columns=["start", "end", "readings"])
    groups = (times.diff() > gap).cumsum()
    return times.groupby(groups).agg(start="min", end="max", readings="size").reset_index(drop=True)


class WaterNetworkDataService:
    """Loads the scored tables that build_data.py makes."""

    def __init__(self, year: int = 2018) -> None:
        self.year = year
        self.telemetry = pd.read_parquet(processed_path(year, "telemetry"))
        self.scores = pd.read_parquet(processed_path(year, "scores"))
        self.leaks = leak_events(year)

    def get_data_source_banner(self) -> str:
        return HISTORICAL_BADGE

    def get_sensor_metadata(self) -> pd.DataFrame:
        return sensor_table().copy()

    def get_telemetry_dataframe(self) -> pd.DataFrame:
        return self.telemetry.rename_axis("timestamp").reset_index()

    def get_sensor_series(self, sensor_id: str, start, end) -> pd.Series:
        if sensor_id not in self.telemetry.columns:
            raise ValueError(f"Sensor '{sensor_id}' is not in the readings.")
        return self.telemetry.loc[start:end, sensor_id]

    def get_model_alerts(self) -> pd.DataFrame:
        """Every reading the anomaly detector flagged outside its training period."""
        tested = self.scores[self.scores.index >= ANOMALY_TEST_START]
        flagged = tested[tested["is_anomaly"]]
        return pd.DataFrame(
            {
                "alert_id": [f"AG-{self.year}-{n:05d}" for n in range(1, len(flagged) + 1)],
                "detected_at": flagged.index.strftime(TIMESTAMP_FORMAT),
                "anomaly_score": flagged["anomaly_score"].to_numpy(),
                "severity": flagged["Risk_Level"].to_numpy(),
                "risk_score": flagged["Risk_Score"].to_numpy(),
            }
        )

    def get_episodes(self) -> pd.DataFrame:
        """Alerts as the monitor would raise them: one row per period of trouble."""
        tested = self.scores[self.scores.index >= ANOMALY_TEST_START]
        parts = []
        for name, active in (
            ("Unusual sensor pattern", tested["is_anomaly"]),
            ("High leakage risk", self.scores["Persistent_Alert"]),
            ("Critical leakage risk",
             self.scores["Persistent_Alert"].eq(1) & self.scores["Risk_Level"].eq("Critical")),
        ):
            episodes = group_episodes(active)
            episodes.insert(0, "alert", name)
            parts.append(episodes)
        table = pd.concat([p for p in parts if len(p)], ignore_index=True)
        table["peak_risk"] = [
            self.scores.loc[r.start:r.end, "Risk_Score"].max() for r in table.itertuples()
        ]
        table["severity"] = pd.cut(
            table["peak_risk"], [0, 25, 50, 75, 101], right=False,
            labels=["Low", "Moderate", "High", "Critical"],
        ).astype(str)
        return table.sort_values("start", ascending=False).reset_index(drop=True)

    def get_network_kpis(self, at: pd.Timestamp | None = None) -> dict[str, Any]:
        at = self.telemetry.index[-1] if at is None else pd.Timestamp(at)
        now = self.telemetry.loc[:at].iloc[-1]
        score = self.scores.loc[:at].iloc[-1] if at >= self.scores.index[0] else None
        meta = sensor_table()
        pressure = now[list(meta.loc[meta["sensor_type"] == "pressure", "sensor_id"])]
        return {
            "timestamp": now.name,
            "total_sensors": len(meta),
            "avg_pressure_m": float(pressure.mean()),
            "min_pressure_m": float(pressure.min()),
            "min_pressure_sensor": pressure.idxmin().split("_", 1)[1],
            "inflow_m3h": float(now["flow_p227"] + now["flow_p235"]),
            "tank_level_m": float(now["level_T1"]),
            "risk_score": None if score is None else float(score["Risk_Score"]),
            "risk_level": "Unknown" if score is None else str(score["Risk_Level"]),
        }

    def get_zone_summary(self, at: pd.Timestamp | None = None) -> pd.DataFrame:
        at = self.telemetry.index[-1] if at is None else pd.Timestamp(at)
        now = self.telemetry.loc[:at].iloc[-1]
        meta = sensor_table()
        rows = []
        for zone, group in meta[meta["zone"] != "Inlet"].groupby("zone"):
            pressure = now[list(group.loc[group["sensor_type"] == "pressure", "sensor_id"])]
            rows.append(
                {
                    "Area": zone,
                    "Sensors": len(group),
                    "Average (m)": round(float(pressure.mean()), 1),
                    "Lowest (m)": round(float(pressure.min()), 1),
                }
            )
        return pd.DataFrame(rows)
