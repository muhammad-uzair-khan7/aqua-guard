from __future__ import annotations

from pathlib import Path
from typing import Any

from database.db_manager import DatabaseManager
from utils.constants import INCIDENT_STATUSES, SAMPLE_OFFICERS


class IncidentService:
    """Business logic layer coordinating AquaGuard incidents and alert escalations."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db = DatabaseManager(db_path=db_path)

    def list_incidents(
        self,
        status: str | None = None,
        severity: str | None = None,
        zone: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.db.get_all_incidents(status=status, severity=severity, zone=zone)

    def get_incident(self, incident_id: int) -> dict[str, Any] | None:
        return self.db.get_incident_by_id(incident_id)

    def get_summary(self) -> dict[str, Any]:
        return self.db.get_incident_summary()

    def get_logs(self, incident_id: int) -> list[dict[str, Any]]:
        return self.db.get_incident_logs(incident_id)

    def create_manual_incident(
        self,
        title: str,
        description: str,
        pipe_id: str,
        node_id: str,
        zone: str,
        severity: str,
        estimated_loss_lps: float = 0.0,
        assigned_to: str = "Unassigned",
        created_by: str = "Operator",
        status: str = "Pending",
    ) -> int:
        return self.db.create_incident(
            title=title,
            description=description,
            pipe_id=pipe_id or "Unknown",
            node_id=node_id or "Unknown",
            zone=zone,
            severity=severity,
            status=status,
            source="Operator Report",
            estimated_loss_lps=estimated_loss_lps,
            assigned_to=assigned_to or "Unassigned",
            created_by=created_by,
        )

    def record_event(self, event, source: str) -> tuple[int, bool]:
        """
        Opens an incident for a monitor event, once per event.
        Returns (incident_id, created_new).

        The models look at the whole network, so the incident says the location
        is not known instead of guessing a pipe.
        """
        existing = self.db.find_by_event_key(event.key)
        if existing:
            return int(existing["id"]), False
        new_id = self.db.create_incident(
            title=event.title,
            description=event.summary,
            pipe_id="Not located",
            node_id="Network-wide",
            zone="Network-wide",
            severity=event.severity,
            status="Pending",
            source=source,
            detected_at=event.detected_at.strftime("%Y-%m-%d %H:%M:%S"),
            created_by="AquaGuard monitor",
            event_key=event.key,
        )
        return new_id, True

    def update(self, incident_id: int, **changes: Any) -> bool:
        return self.db.update_incident(incident_id, **changes)

    def plan_maintenance(self, incident_id: int, **details: Any) -> bool:
        return self.db.update_maintenance_details(incident_id, **details)

    def complete_maintenance(self, incident_id: int, **details: Any) -> bool:
        return self.db.complete_maintenance(incident_id, **details)

    def officers(self) -> list[dict[str, Any]]:
        """The officers that were added, or the labelled demo ones while there are none."""
        return self.db.get_officers() or [dict(o) for o in SAMPLE_OFFICERS]

    def add_officer(self, name: str, post: str, authority: str, email: str = "") -> None:
        self.db.add_officer(name, post, authority, email)

    def assign_officer(self, incident_id: int, **details: Any) -> bool:
        return self.db.assign_officer(incident_id, **details)

    def record_action(
        self, incident_id: int, action: str, note: str, changed_by: str, new_status: str
    ) -> bool:
        """Logs what an officer did, and moves the status when it changed."""
        incident = self.get_incident(incident_id)
        if not incident:
            return False
        text = f"{action}: {note.strip()}" if note.strip() else action
        if new_status == incident["status"]:
            return self.add_note(incident_id, text, changed_by)
        return self.update(incident_id, new_status=new_status, note=text, changed_by=changed_by)

    def cases(self) -> list[dict[str, Any]]:
        """Every incident with when it was opened and the last thing done about it."""
        logs: dict[int, list[dict[str, Any]]] = {}
        for log in self.get_all_logs():  # newest first
            logs.setdefault(log["incident_id"], []).append(log)
        cases = []
        for item in self.list_incidents():
            own = logs.get(item["id"], [])
            # A replayed incident was detected in 2018 or 2019 but opened today.
            opened = own[-1]["created_at"] if own else item["detected_at"] or item["updated_at"]
            cases.append({**item, "opened_at": opened, "last_log": own[0] if own else None})
        return cases

    @staticmethod
    def stages(incident: dict[str, Any], logs: list[dict[str, Any]]) -> list[tuple[str, bool, str]]:
        """(stage, reached, time) from report to repair. Time is empty if it was not recorded."""
        def last(test) -> str:
            return next((log["created_at"] for log in reversed(logs) if test(log)), "")

        assigned = (incident["assigned_official"] or "Unassigned") != "Unassigned"
        stages = [
            ("Reported", True, logs[0]["created_at"] if logs else incident["detected_at"] or ""),
            ("Officer assigned", assigned, last(lambda log: log["action"] == "OFFICER_ASSIGNED")),
        ]
        reached = INCIDENT_STATUSES.index(incident["status"]) if incident["status"] in INCIDENT_STATUSES else 0
        for rank, status in enumerate(INCIDENT_STATUSES[1:], start=1):
            when = last(lambda log: log["new_status"] == status and log["old_status"] != status)
            stages.append((status, rank <= reached, when if rank <= reached else ""))
        return stages

    def get_all_logs(self) -> list[dict[str, Any]]:
        return self.db.get_all_logs()

    def add_note(
        self, incident_id: int, note: str, changed_by: str = "Operator", action: str = "NOTE_ADDED"
    ) -> bool:
        return self.db.add_incident_note(
            incident_id=incident_id, note=note, changed_by=changed_by, action=action
        )
