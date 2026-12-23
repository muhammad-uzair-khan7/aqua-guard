from __future__ import annotations

import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from utils.constants import (
    INCIDENT_STATUSES,
    PROJECT_ROOT,
    TIMESTAMP_FORMAT,
)

DEFAULT_DB_PATH = PROJECT_ROOT / "database" / "aquaguard.db"
VALID_SEVERITIES = ("Low", "Moderate", "High", "Critical")

# New Part 3 fields
MAINTENANCE_FIELDS = {
    "department": "TEXT DEFAULT 'Unassigned'",
    "assigned_official": "TEXT DEFAULT 'Unassigned'",
    "proposed_solution": "TEXT DEFAULT ''",
    "maintenance_team": "TEXT DEFAULT 'Unassigned'",
    "expected_repair_date": "TEXT",
    "actual_completion_date": "TEXT",
    "evidence": "TEXT DEFAULT ''",
    "authority": "TEXT DEFAULT 'Unassigned'",
    # Identifies the monitor event behind an incident, so it is recorded once.
    "event_key": "TEXT",
}


def _now_str() -> str:
    return datetime.now().strftime(TIMESTAMP_FORMAT)


class DatabaseManager:
    """Handles all persistent SQLite operations for AquaGuard incidents."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        # AQUAGUARD_DB lets tests and demonstrations use a separate database file.
        self.db_path = Path(db_path or os.environ.get("AQUAGUARD_DB") or DEFAULT_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        """Creates tables and safely migrates older databases."""

        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_code TEXT UNIQUE,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    pipe_id TEXT DEFAULT 'Unknown',
                    node_id TEXT DEFAULT 'Unknown',
                    zone TEXT DEFAULT 'Unassigned',
                    severity TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Pending',
                    source TEXT NOT NULL DEFAULT 'Operator Report',
                    estimated_loss_lps REAL DEFAULT 0.0,
                    assigned_to TEXT DEFAULT 'Unassigned',
                    detected_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    resolved_at TEXT
                );
                """
            )

            # Add new fields to existing databases without deleting records.
            existing_columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(incidents)").fetchall()
            }

            for column, definition in MAINTENANCE_FIELDS.items():
                if column not in existing_columns:
                    conn.execute(
                        f"ALTER TABLE incidents ADD COLUMN {column} {definition};"
                    )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS incident_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id INTEGER NOT NULL,
                    action TEXT NOT NULL,
                    old_status TEXT,
                    new_status TEXT,
                    note TEXT DEFAULT '',
                    changed_by TEXT DEFAULT 'System',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (incident_id)
                        REFERENCES incidents (id) ON DELETE CASCADE
                );
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS officers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    post TEXT NOT NULL,
                    authority TEXT NOT NULL,
                    email TEXT DEFAULT '',
                    UNIQUE (name, authority)
                );
                """
            )
            if "email" not in {row["name"] for row in conn.execute("PRAGMA table_info(officers)")}:
                conn.execute("ALTER TABLE officers ADD COLUMN email TEXT DEFAULT '';")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    event_key TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    recipient TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detail TEXT DEFAULT ''
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_notifications_event ON notifications (event_key);"
            )

            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents (status);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_incidents_zone ON incidents (zone);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_logs_incident_id ON incident_logs (incident_id);"
            )

    def create_incident(
        self,
        title: str,
        description: str = "",
        pipe_id: str = "Unknown",
        node_id: str = "Unknown",
        zone: str = "Unassigned",
        severity: str = "Moderate",
        status: str = "Pending",
        source: str = "Operator Report",
        estimated_loss_lps: float = 0.0,
        assigned_to: str = "Unassigned",
        detected_at: str | None = None,
        created_by: str = "Operator",
        event_key: str | None = None,
    ) -> int:

        if not title or not title.strip():
            raise ValueError("Incident title cannot be empty.")
        if severity not in VALID_SEVERITIES:
            raise ValueError(f"Invalid severity '{severity}'. Must be one of {VALID_SEVERITIES}.")
        if status not in INCIDENT_STATUSES:
            raise ValueError(f"Invalid status '{status}'. Must be one of {INCIDENT_STATUSES}.")

        now = _now_str()
        detected_ts = detected_at or now
        resolved_ts = now if status == "Resolved" else None

        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO incidents (
                    incident_code, title, description, pipe_id, node_id, zone,
                    severity, status, source, estimated_loss_lps, assigned_to,
                    detected_at, updated_at, resolved_at, event_key
                )
                VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    title.strip(),
                    description.strip(),
                    pipe_id.strip(),
                    node_id.strip(),
                    zone.strip(),
                    severity,
                    status,
                    source.strip(),
                    float(estimated_loss_lps),
                    assigned_to.strip(),
                    detected_ts,
                    now,
                    resolved_ts,
                    event_key,
                ),
            )

            incident_id = int(cursor.lastrowid)
            incident_code = f"INC-{incident_id:04d}"

            conn.execute(
                "UPDATE incidents SET incident_code = ? WHERE id = ?;",
                (incident_code, incident_id),
            )

            self._log(
                conn, incident_id, "CREATED", None, status,
                f"Incident created via {source}.", created_by, now
            )

            return incident_id

    @staticmethod
    def _log(
        conn: sqlite3.Connection,
        incident_id: int,
        action: str,
        old_status: str | None,
        new_status: str | None,
        note: str,
        changed_by: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO incident_logs (
                incident_id, action, old_status, new_status,
                note, changed_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                incident_id, action, old_status, new_status,
                note, changed_by, now
            ),
        )

    def get_all_incidents(
        self,
        status: str | None = None,
        severity: str | None = None,
        zone: str | None = None,
    ) -> list[dict[str, Any]]:

        query = "SELECT * FROM incidents WHERE 1=1"
        params: list[Any] = []

        if status and status != "All":
            query += " AND status = ?"
            params.append(status)
        if severity and severity != "All":
            query += " AND severity = ?"
            params.append(severity)
        if zone and zone != "All":
            query += " AND zone = ?"
            params.append(zone)

        query += " ORDER BY id DESC"

        with self._get_connection() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def get_incident_by_id(self, incident_id: int) -> dict[str, Any] | None:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM incidents WHERE id = ?", (incident_id,)
            ).fetchone()
            return dict(row) if row else None

    def find_by_event_key(self, event_key: str) -> dict[str, Any] | None:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM incidents WHERE event_key = ?", (event_key,)
            ).fetchone()
            return dict(row) if row else None

    def update_incident(
        self,
        incident_id: int,
        new_status: str,
        severity: str | None = None,
        estimated_loss_lps: float | None = None,
        note: str = "",
        assigned_to: str | None = None,
        changed_by: str = "Operator",
    ) -> bool:
        """Updates status, severity, loss and crew, and logs what changed."""

        if new_status not in INCIDENT_STATUSES:
            raise ValueError(f"Invalid status '{new_status}'.")
        if severity is not None and severity not in VALID_SEVERITIES:
            raise ValueError(f"Invalid severity '{severity}'.")

        existing = self.get_incident_by_id(incident_id)
        if not existing:
            return False

        now = _now_str()
        old_status = existing["status"]
        new_values = {
            "status": new_status,
            "severity": severity or existing["severity"],
            "estimated_loss_lps": (
                existing["estimated_loss_lps"]
                if estimated_loss_lps is None
                else float(estimated_loss_lps)
            ),
            "assigned_to": (assigned_to or "").strip() or existing["assigned_to"],
        }
        labels = {
            "status": "Status",
            "severity": "Severity",
            "estimated_loss_lps": "Estimated loss (L/s)",
            "assigned_to": "Crew",
        }
        changes = [
            f"{labels[key]}: {existing[key]} to {value}"
            for key, value in new_values.items()
            if existing[key] != value
        ]
        if not changes and not note.strip():
            return True

        # A reopened incident is no longer resolved; a resolved one keeps its first date.
        resolved_at = (existing["resolved_at"] or now) if new_status == "Resolved" else None

        with self._get_connection() as conn:
            conn.execute(
                """
                UPDATE incidents
                SET status = ?, severity = ?, estimated_loss_lps = ?, assigned_to = ?,
                    updated_at = ?, resolved_at = ?
                WHERE id = ?;
                """,
                (*new_values.values(), now, resolved_at, incident_id),
            )

            details = "; ".join(filter(None, ["; ".join(changes), note.strip()]))
            self._log(
                conn, incident_id,
                "STATUS_CHANGE" if old_status != new_status else "DETAILS_UPDATED",
                old_status, new_status, details, changed_by, now
            )

        return True

    def update_maintenance_details(
        self,
        incident_id: int,
        department: str = "Unassigned",
        assigned_official: str = "Unassigned",
        proposed_solution: str = "",
        maintenance_team: str = "Unassigned",
        expected_repair_date: str | None = None,
        evidence: str = "",
        changed_by: str = "Operator",
    ) -> bool:
        """Updates department assignment and planned maintenance details."""

        existing = self.get_incident_by_id(incident_id)
        if not existing:
            return False

        now = _now_str()

        with self._get_connection() as conn:
            conn.execute(
                """
                UPDATE incidents
                SET department = ?,
                    assigned_official = ?,
                    proposed_solution = ?,
                    maintenance_team = ?,
                    expected_repair_date = ?,
                    evidence = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    department.strip(),
                    assigned_official.strip(),
                    proposed_solution.strip(),
                    maintenance_team.strip(),
                    expected_repair_date,
                    evidence.strip(),
                    now,
                    incident_id,
                ),
            )

            note = (
                f"Department: {department}; Official: {assigned_official}; "
                f"Team: {maintenance_team}; Expected repair: "
                f"{expected_repair_date or 'Not scheduled'}; "
                f"Proposed solution: {proposed_solution}"
            )

            self._log(
                conn, incident_id, "MAINTENANCE_DETAILS_UPDATED",
                existing["status"], existing["status"],
                note, changed_by, now
            )

        return True

    def assign_officer(
        self, incident_id: int, officer: str, authority: str, note: str = "",
        changed_by: str = "Operator",
    ) -> bool:
        """Sets who is responsible for the incident, and logs the handover."""
        existing = self.get_incident_by_id(incident_id)
        if not existing:
            return False
        now = _now_str()
        before = existing["assigned_official"] or "Unassigned"
        details = f"Assigned to {officer}, {authority}"
        if before not in ("Unassigned", officer):
            details += f" (was {before})"
        with self._get_connection() as conn:
            conn.execute(
                "UPDATE incidents SET assigned_official = ?, authority = ?, updated_at = ? WHERE id = ?;",
                (officer, authority, now, incident_id),
            )
            self._log(
                conn, incident_id, "OFFICER_ASSIGNED", existing["status"], existing["status"],
                "; ".join(filter(None, [details, note.strip()])), changed_by, now,
            )
        return True

    def get_officers(self) -> list[dict[str, Any]]:
        with self._get_connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM officers ORDER BY authority, name")]

    def add_officer(self, name: str, post: str, authority: str, email: str = "") -> None:
        values = [name.strip(), post.strip(), authority.strip()]
        if not all(values):
            raise ValueError("Enter the officer's name, post and authority.")
        email = email.strip()
        if email and not re.fullmatch(r"[^@\s,]+@[^@\s,]+\.[^@\s,]+", email):
            raise ValueError(f"{email} is not an email address.")
        try:
            with self._get_connection() as conn:
                conn.execute("INSERT INTO officers (name, post, authority, email) VALUES (?, ?, ?, ?)", [*values, email])
        except sqlite3.IntegrityError:
            raise ValueError(f"{values[0]} is already listed for {values[2]}.") from None

    def complete_maintenance(
        self,
        incident_id: int,
        actual_completion_date: str,
        evidence: str = "",
        note: str = "",
        changed_by: str = "Operator",
    ) -> bool:
        """Records completed maintenance and resolves the incident."""

        if not actual_completion_date:
            raise ValueError("Actual completion date is required.")

        existing = self.get_incident_by_id(incident_id)
        if not existing:
            return False

        now = _now_str()

        with self._get_connection() as conn:
            conn.execute(
                """
                UPDATE incidents
                SET actual_completion_date = ?,
                    evidence = ?,
                    status = 'Resolved',
                    resolved_at = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    actual_completion_date,
                    evidence.strip(),
                    now,
                    now,
                    incident_id,
                ),
            )

            self._log(
                conn, incident_id, "MAINTENANCE_COMPLETED",
                existing["status"], "Resolved",
                note.strip() or "Maintenance work marked as completed.",
                changed_by, now
            )

        return True

    def add_incident_note(
        self, incident_id: int, note: str, changed_by: str = "Operator", action: str = "NOTE_ADDED"
    ) -> bool:

        if not note or not note.strip():
            raise ValueError("Note cannot be empty.")

        existing = self.get_incident_by_id(incident_id)
        if not existing:
            return False

        now = _now_str()

        with self._get_connection() as conn:
            conn.execute(
                "UPDATE incidents SET updated_at = ? WHERE id = ?;",
                (now, incident_id),
            )

            self._log(
                conn, incident_id, action,
                existing["status"], existing["status"],
                note.strip(), changed_by, now
            )

        return True

    def delete_incident(self, incident_id: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.execute(
                "DELETE FROM incidents WHERE id = ?", (incident_id,)
            )
            return cursor.rowcount > 0

    def get_incident_logs(self, incident_id: int) -> list[dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM incident_logs
                WHERE incident_id = ?
                ORDER BY id ASC;
                """,
                (incident_id,),
            ).fetchall()

            return [dict(row) for row in rows]

    def get_all_logs(self) -> list[dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT i.incident_code, l.* FROM incident_logs l
                LEFT JOIN incidents i ON i.id = l.incident_id
                ORDER BY l.id DESC;
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def add_notification(
        self, event_key: str, channel: str, recipient: str,
        subject: str, body: str, status: str, detail: str = "",
    ) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO notifications (
                    created_at, event_key, channel, recipient, subject, body, status, detail
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (_now_str(), event_key, channel, recipient, subject, body, status, detail),
            )

    def get_notifications(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(row) for row in rows]

    def count_sent_since(self, since: str) -> int:
        with self._get_connection() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM notifications WHERE status = 'sent' AND created_at >= ?",
                (since,),
            ).fetchone()[0]

    def was_notified(self, event_key: str, channel: str, recipient: str) -> bool:
        with self._get_connection() as conn:
            return conn.execute(
                """
                SELECT 1 FROM notifications
                WHERE event_key = ? AND channel = ? AND recipient = ?
                  AND status IN ('sent', 'test') LIMIT 1
                """,
                (event_key, channel, recipient),
            ).fetchone() is not None

    def get_incident_summary(self) -> dict[str, Any]:
        with self._get_connection() as conn:
            total = conn.execute(
                "SELECT COUNT(*) FROM incidents"
            ).fetchone()[0]

            status_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM incidents GROUP BY status"
            ).fetchall()

            severity_rows = conn.execute(
                "SELECT severity, COUNT(*) AS cnt FROM incidents GROUP BY severity"
            ).fetchall()

            loss_row = conn.execute(
                """
                SELECT COALESCE(SUM(estimated_loss_lps), 0.0)
                FROM incidents WHERE status != 'Resolved'
                """
            ).fetchone()[0]

        by_status = {status: 0 for status in INCIDENT_STATUSES}
        for row in status_rows:
            by_status[row["status"]] = row["cnt"]

        by_severity = {sev: 0 for sev in VALID_SEVERITIES}
        for row in severity_rows:
            by_severity[row["severity"]] = row["cnt"]

        open_count = total - by_status.get("Resolved", 0)

        return {
            "total": total,
            "open": open_count,
            "resolved": by_status.get("Resolved", 0),
            "active_estimated_loss_lps": round(float(loss_row), 2),
            "by_status": by_status,
            "by_severity": by_severity,
        }

    # Deliberately no automatic demo incident seeding.
