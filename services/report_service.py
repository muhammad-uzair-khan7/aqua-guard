"""A printable report for one incident."""
from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any

FIELDS = [
    ("Status", "status"), ("Severity", "severity"), ("Detected", "detected_at"),
    ("Source", "source"), ("Area", "zone"), ("Pipe", "pipe_id"), ("Node", "node_id"),
    ("Estimated loss (L/s)", "estimated_loss_lps"), ("Field crew", "assigned_to"),
    ("Department", "department"), ("Authority", "authority"),
    ("Responsible official", "assigned_official"),
    ("Proposed solution", "proposed_solution"), ("Maintenance team", "maintenance_team"),
    ("Expected repair", "expected_repair_date"), ("Completed", "actual_completion_date"),
    ("Evidence", "evidence"), ("Resolved", "resolved_at"),
]


def incident_report_html(incident: dict[str, Any], logs: list[dict[str, Any]]) -> str:
    text = lambda value: escape(str(value if value not in (None, "") else "Not recorded"))
    details = "".join(
        f"<tr><th>{label}</th><td>{text(incident.get(key))}</td></tr>" for label, key in FIELDS
    )
    history = "".join(
        f"<tr><td>{text(log['created_at'])}</td><td>{text(log['changed_by'])}</td>"
        f"<td>{text(log['action'].replace('_', ' ').capitalize())}</td><td>{text(log['note'])}</td></tr>"
        for log in logs
    )
    code = text(incident.get("incident_code"))
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{code} report</title>
<style>
body {{ font: 15px/1.5 "Segoe UI", Arial, sans-serif; color:#191919; max-width:820px; margin:32px auto; padding:0 20px; }}
table {{ border-collapse:collapse; width:100%; margin:12px 0 28px; }}
th, td {{ text-align:left; vertical-align:top; padding:7px 10px; border-bottom:1px solid #ddd; overflow-wrap:anywhere; }}
.note {{ color:#666; font-size:13px; }}
</style></head><body>
<h1>{code}: {text(incident.get('title'))}</h1>
<p>{text(incident.get('description'))}</p>
<h2>Details</h2><table>{details}</table>
<h2>History</h2><table><tr><th>Time</th><th>By</th><th>Action</th><th>Note</th></tr>{history}</table>
<p class="note">Made by AquaGuard on {datetime.now():%d %b %Y %H:%M}. AquaGuard is an academic prototype
running on benchmark data. A model alert is not proof of a leak.</p>
</body></html>"""
