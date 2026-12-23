"""Scores readings one at a time, as they would arrive, and raises alerts.

Readings come from a replay of a benchmark year, or from data/live/readings.csv,
which another program can add rows to.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from services.incident_service import IncidentService
from services.notification_service import NotificationService
from services.pipeline import (
    anomaly_column_map, risk_pipeline, score_anomalies, score_risk,
)
from utils.constants import SAMPLING_INTERVAL_MINUTES

STEP = pd.Timedelta(minutes=SAMPLING_INTERVAL_MINUTES)
HISTORY = 13  # readings the risk model needs to score one
KIND_NAMES = {"anomaly": "Unusual sensor pattern", "risk": "High leakage risk"}


@dataclass(frozen=True)
class Event:
    key: str
    kind: str
    detected_at: pd.Timestamp
    severity: str
    risk_score: float
    probability: float
    title: str
    summary: str


@dataclass
class Reading:
    timestamp: pd.Timestamp
    is_anomaly: bool = False
    anomaly_score: float = np.nan
    risk_score: float = np.nan
    risk_level: str = ""
    problem: str = ""
    events: tuple[Event, ...] = ()


class Monitor:
    """Feed it readings in time order with ``process``."""

    def __init__(
        self,
        source: str,
        run_id: str,
        notifier: NotificationService | None = None,
        incidents: IncidentService | None = None,
        quiet_hours: float = 24.0,
    ) -> None:
        self.source = source
        self.run_id = run_id
        self.notifier = notifier
        self.incidents = incidents
        self.quiet = pd.Timedelta(hours=quiet_hours)
        self.columns = list(anomaly_column_map().values())
        self.needed_in_a_row = risk_pipeline().engine.config["minimum_persistent_observations"]
        risk_pipeline().engine.regressor.n_jobs = 1  # faster than threads for one reading
        self.buffer = pd.DataFrame(columns=self.columns, dtype=float)
        self.alert_streak = 0
        self.last_active: dict[str, pd.Timestamp] = {}
        self.last_critical: dict[str, pd.Timestamp] = {}

    def process(self, timestamp: pd.Timestamp, values: pd.Series) -> Reading:
        timestamp = pd.Timestamp(timestamp)
        row = pd.to_numeric(values.reindex(self.columns), errors="coerce")
        if not np.isfinite(row.to_numpy(dtype=float)).all():
            bad = [c for c in self.columns if not np.isfinite(row[c])]
            self._restart()
            return Reading(timestamp, problem=f"No valid value for {', '.join(bad[:5])}"
                           + (f" and {len(bad) - 5} more" if len(bad) > 5 else ""))
        problem = ""
        if len(self.buffer):
            gap = timestamp - self.buffer.index[-1]
            if gap <= pd.Timedelta(0):
                return Reading(timestamp, problem="Repeated or out-of-order reading, ignored")
            if gap != STEP:
                problem = f"Gap of {gap} in the readings, history restarted"
                self._restart()
        new = pd.DataFrame([row.to_numpy(dtype=float)], index=[timestamp], columns=self.columns)
        self.buffer = new if self.buffer.empty else pd.concat([self.buffer, new]).tail(HISTORY)
        if len(self.buffer) < HISTORY:
            return Reading(timestamp, problem=problem)

        anomaly = score_anomalies(self.buffer).iloc[-1]
        risk = score_risk(self.buffer).iloc[-1]
        self.alert_streak = self.alert_streak + 1 if risk["Alert_Flag"] else 0
        reading = Reading(
            timestamp,
            is_anomaly=bool(anomaly["is_anomaly"]),
            anomaly_score=float(anomaly["anomaly_score"]),
            risk_score=float(risk["Risk_Score"]),
            risk_level=str(risk["Risk_Level"]),
            problem=problem,
        )
        found = []
        if reading.is_anomaly:
            found.append(self._event("anomaly", reading, risk))
        if self.alert_streak >= self.needed_in_a_row:
            found.append(self._event("risk", reading, risk))
        reading.events = tuple(e for e in found if e)
        for event in reading.events:
            self._handle(event)
        return reading

    def _restart(self) -> None:
        self.buffer = self.buffer.iloc[0:0]
        self.alert_streak = 0

    def _was_quiet(self, last_seen: dict[str, pd.Timestamp], kind: str, now: pd.Timestamp) -> bool:
        last, last_seen[kind] = last_seen.get(kind), now
        return last is None or now - last > self.quiet

    def _event(self, kind: str, reading: Reading, risk: pd.Series) -> Event | None:
        """A new event after a quiet period, or on becoming critical after one.

        The second rule matters because a small leak can keep the risk raised for
        months. A larger leak in that time still has to raise its own alert.
        """
        now = reading.timestamp
        is_new = self._was_quiet(self.last_active, kind, now)
        if reading.risk_level == "Critical":
            is_critical = self._was_quiet(self.last_critical, kind, now)
        else:
            is_critical = False
        if not (is_new or is_critical):
            return None

        name = KIND_NAMES[kind] if is_new else f"{KIND_NAMES[kind]} is now critical"
        if kind == "anomaly":
            reason = "The anomaly detector flagged this reading as unlike normal operation."
        else:
            reason = (
                f"The leakage-risk model has been above its alert level for "
                f"{self.needed_in_a_row} readings in a row."
            )
        return Event(
            key=f"{self.run_id}:{kind}:{now:%Y%m%d%H%M}",
            kind=kind,
            detected_at=now,
            severity=reading.risk_level,
            risk_score=reading.risk_score,
            probability=float(risk["Elevated_Leakage_Probability"]),
            title=name,
            summary=f"{reason} Risk score {reading.risk_score:.0f} out of 100 "
                    f"({reading.risk_level}). This is a sign to investigate, not a confirmed leak, "
                    "and the location is not known yet.",
        )

    def _handle(self, event: Event) -> None:
        code = ""
        if self.incidents:
            incident_id, _ = self.incidents.record_event(event, source=self.source)
            code = f"INC-{incident_id:04d}"
        if self.notifier:
            subject = f"AquaGuard {event.severity.upper()}: {event.title}"
            lines = [
                f"Source: {self.source}",
                f"Reading time: {event.detected_at:%d %b %Y %H:%M}",
                "",
                event.summary,
            ]
            if code:
                lines += ["", f"Incident: {code}"]
            self.notifier.notify(event.key, subject, "\n".join(lines))


def write_sample_rows(path: Path, rows: pd.DataFrame, start_file: bool) -> None:
    """Adds past readings to the sample live file, as a sensor program would."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rows.rename_axis("Timestamp").to_csv(path, mode="w" if start_file else "a", header=start_file)


def read_new_rows(path: Path, after: pd.Timestamp | None) -> pd.DataFrame:
    """Rows in the live file later than ``after``. Empty if the file is not there."""
    if not path.is_file():
        return pd.DataFrame()
    text = path.read_text(encoding="utf-8-sig")
    # A row without a line ending is still being written, so it waits.
    text = text[: text.rfind("\n") + 1]
    if not text.strip():
        return pd.DataFrame()
    frame = pd.read_csv(io.StringIO(text))
    if "Timestamp" not in frame.columns:
        raise ValueError(f"{path.name} needs a Timestamp column.")
    frame["Timestamp"] = pd.to_datetime(frame["Timestamp"], errors="coerce")
    if frame["Timestamp"].isna().all():
        raise ValueError(f"No Timestamp in {path.name} is a date and time, such as 2026-12-22 14:05:00.")
    frame = frame.dropna(subset=["Timestamp"]).set_index("Timestamp").sort_index()
    return frame if after is None else frame[frame.index > after]
