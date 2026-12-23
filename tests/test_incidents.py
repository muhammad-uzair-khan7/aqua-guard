import sqlite3

import pytest

from database.db_manager import DatabaseManager
from services.incident_service import IncidentService
from services.report_service import incident_report_html


def new(service, **extra):
    values = dict(title="Low pressure", description="", pipe_id="p257", node_id="n105",
                  zone="Area A", severity="High", created_by="Sara")
    return service.create_manual_incident(**{**values, **extra})


def test_full_repair_workflow_is_in_the_history():
    service = IncidentService()
    number = new(service)
    service.update(number, new_status="Under Investigation", severity="Critical",
                   assigned_to="Field Crew Alpha", note="Crew sent", changed_by="Sara")
    service.plan_maintenance(number, department="Pipe Maintenance", assigned_official="Ali",
                             proposed_solution="Clamp", maintenance_team="Team 2",
                             expected_repair_date="2026-12-30", evidence="", changed_by="Ali")
    service.complete_maintenance(number, actual_completion_date="2026-12-29",
                                 evidence="Report 14", changed_by="Ali")
    item, logs = service.get_incident(number), service.get_logs(number)
    assert item["incident_code"] == f"INC-{number:04d}" and item["status"] == "Resolved"
    assert item["resolved_at"] and item["evidence"] == "Report 14"
    assert [log["action"] for log in logs] == [
        "CREATED", "STATUS_CHANGE", "MAINTENANCE_DETAILS_UPDATED", "MAINTENANCE_COMPLETED"]
    assert [log["changed_by"] for log in logs] == ["Sara", "Sara", "Ali", "Ali"]
    assert "Severity: High to Critical" in logs[1]["note"] and "Crew sent" in logs[1]["note"]


def test_reopening_clears_the_resolved_date():
    service = IncidentService()
    number = new(service)
    service.update(number, new_status="Resolved")
    assert service.get_incident(number)["resolved_at"]
    service.update(number, new_status="In Progress")
    assert service.get_incident(number)["resolved_at"] is None


def test_older_database_is_upgraded_without_losing_records(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute("""CREATE TABLE incidents (id INTEGER PRIMARY KEY AUTOINCREMENT,
            incident_code TEXT UNIQUE, title TEXT NOT NULL, description TEXT, pipe_id TEXT,
            node_id TEXT, zone TEXT, severity TEXT NOT NULL, status TEXT NOT NULL,
            source TEXT NOT NULL, estimated_loss_lps REAL, assigned_to TEXT,
            detected_at TEXT NOT NULL, updated_at TEXT NOT NULL, resolved_at TEXT)""")
        conn.execute("""INSERT INTO incidents (title, severity, status, source, detected_at, updated_at)
                        VALUES ('Old', 'Low', 'Pending', 'x', '', '')""")
    items = DatabaseManager(path).get_all_incidents()
    assert items[0]["title"] == "Old" and items[0]["department"] == "Unassigned"


def test_report_escapes_typed_text():
    service = IncidentService()
    number = new(service, title="<script>alert(1)</script>")
    page = incident_report_html(service.get_incident(number), service.get_logs(number))
    assert "<script>" not in page and "&lt;script&gt;" in page


def test_invalid_values_are_refused():
    with pytest.raises(ValueError):
        new(IncidentService(), severity="Huge")


def test_officer_actions_and_current_status_are_tracked():
    service = IncidentService()
    number = new(service)
    assert all("(demo)" in o["name"] and "(demo)" in o["authority"] for o in service.officers())
    service.add_officer("Sara Noor", "Engineer", "Water Board")
    assert [o["name"] for o in service.officers()] == ["Sara Noor"]
    with pytest.raises(ValueError):
        service.add_officer("Sara Noor", "Engineer", "Water Board")

    service.assign_officer(number, officer="Sara Noor", authority="Water Board", changed_by="Ali")
    service.record_action(number, "Site inspected", "Wet ground", "Sara Noor", "Under Investigation")
    service.record_action(number, "Crew sent", "", "Sara Noor", "Under Investigation")
    case = service.cases()[0]
    assert (case["assigned_official"], case["authority"]) == ("Sara Noor", "Water Board")
    assert case["status"] == "Under Investigation" and case["last_log"]["note"] == "Crew sent"
    stages = service.stages(case, service.get_logs(number))
    assert [s[0] for s in stages if s[1]] == ["Reported", "Officer assigned", "Under Investigation"]
    assert all(s[2] for s in stages if s[1])

    # Planning the repair must not remove the officer, and reopening takes the stage back.
    service.record_action(number, "Repair checked", "Dry", "Sara Noor", "Resolved")
    service.record_action(number, "Case reviewed", "Leak is back", "Sara Noor", "In Progress")
    case = service.cases()[0]
    assert case["resolved_at"] is None
    assert not service.stages(case, service.get_logs(number))[-1][1]


CASES = """
import streamlit as st
from views.cases import render_cases
from services.incident_service import IncidentService
render_cases(None, IncidentService())
"""


def test_assigning_can_email_the_officer_and_a_location_can_be_saved():
    from streamlit.testing.v1 import AppTest

    service = IncidentService()
    with pytest.raises(ValueError, match="email address"):
        service.add_officer("Sara Noor", "Engineer", "Water Board", "sara")
    service.add_officer("Sara Noor", "Engineer", "Water Board", "sara@example.test")
    number = service.db.create_incident(title="High leakage risk", severity="High",
                                        detected_at="2018-10-27 00:30:00")
    app = AppTest.from_string(CASES, default_timeout=60).run()
    next(s for s in app.selectbox if s.label == "Officer").select_index(0)
    next(t for t in app.text_input if t.label == "Your name").set_value("Ali")
    next(b for b in app.button if b.label == "Assign").click().run()
    assert not app.exception
    log = service.db.get_notifications()
    assert [(n["recipient"], n["status"]) for n in log] == [("sara@example.test", "test")]
    assert f"INC-{number:04d}" in log[0]["subject"] and "Test mode" in app.success[0].value

    next(b for b in app.button if b.label == "Suggest where to look").click().run()
    assert any("weak suggestion" in w.value for w in app.warning)
    next(b for b in app.button if b.label == "Save this to the case").click().run()
    assert not app.exception
    last = service.get_logs(number)[-1]
    assert last["action"] == "LOCATION_SUGGESTED" and "p322" in last["note"]
    assert service.get_incident(number)["assigned_official"] == "Sara Noor"


def test_officer_list_from_an_earlier_version_gains_the_email_column(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE officers (id INTEGER PRIMARY KEY, name TEXT, post TEXT, authority TEXT)")
        conn.execute("INSERT INTO officers (name, post, authority) VALUES ('A', 'B', 'C')")
    assert DatabaseManager(path).get_officers()[0]["email"] == ""
