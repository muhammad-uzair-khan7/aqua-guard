from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.express as px
import streamlit as st

from services.data_service import WaterNetworkDataService
from services.incident_service import IncidentService
from services.report_service import incident_report_html
from utils.constants import INCIDENT_STATUSES, RISK_COLORS, SEVERITIES
from utils.ui_components import render_card, render_kpi_card, render_page_header, style_figure

CREWS = ["Unassigned", "Field Crew Alpha", "Field Crew Beta", "Field Crew Gamma",
         "Hydraulic Ops Team", "Emergency Repair Unit"]
DEPARTMENTS = ["Unassigned", "Network Operations", "Leak Detection", "Pipe Maintenance",
               "Pumps and Tanks", "Customer Service"]


def _with(options: list[str], value: str | None) -> tuple[list[str], int]:
    """The options, with an unlisted stored value added so it is not lost."""
    value = value or options[0]
    options = options if value in options else [value, *options]
    return options, options.index(value)


def _as_date(value: str | None) -> date | None:
    parsed = pd.to_datetime(value, errors="coerce") if value else pd.NaT
    return None if pd.isna(parsed) else parsed.date()


def _code(incident: dict) -> str:
    return incident["incident_code"] or f"INC-{incident['id']:04d}"


def _saved(text: str) -> None:
    st.session_state["incident_saved"] = text
    st.rerun()


def _update_form(service: IncidentService, item: dict) -> None:
    with st.form(f"update_{item['id']}"):
        c1, c2 = st.columns(2)
        options, index = _with(INCIDENT_STATUSES, item["status"])
        status = c1.selectbox("Status", options, index)
        options, index = _with(SEVERITIES, item["severity"])
        severity = c2.selectbox("Severity", options, index)
        options, index = _with(CREWS, item["assigned_to"])
        crew = c1.selectbox("Field crew", options, index)
        loss = c2.number_input("Estimated loss (L/s), 0 if unknown", 0.0, 200.0,
                               float(item["estimated_loss_lps"] or 0), step=0.5)
        note = st.text_area("Note", placeholder="What was found or done")
        who = st.text_input("Your name", key=f"who_update_{item['id']}")
        if st.form_submit_button("Save", type="primary"):
            if not who.strip():
                st.error("Enter your name, so the history shows who made the change.")
            else:
                service.update(item["id"], new_status=status, severity=severity,
                               estimated_loss_lps=loss, note=note, assigned_to=crew,
                               changed_by=who.strip())
                _saved(f"{_code(item)} saved.")


def _maintenance_form(service: IncidentService, item: dict) -> None:
    with st.form(f"plan_{item['id']}"):
        c1, c2 = st.columns(2)
        options, index = _with(DEPARTMENTS, item["department"])
        department = c1.selectbox("Department", options, index)
        team = c2.text_input("Maintenance team", item["maintenance_team"] or "")
        due = c1.date_input("Expected repair date", _as_date(item["expected_repair_date"]))
        st.caption(f"Responsible officer: {item['assigned_official'] or 'Unassigned'}. "
                   "Change this on the Case tracking page.")
        solution = st.text_area("Proposed solution", item["proposed_solution"] or "")
        evidence = st.text_area("Evidence (report number, photo name or link)", item["evidence"] or "")
        who = st.text_input("Your name", key=f"who_plan_{item['id']}")
        if st.form_submit_button("Save plan", type="primary"):
            if not who.strip():
                st.error("Enter your name, so the history shows who made the change.")
            else:
                service.plan_maintenance(
                    item["id"], department=department,
                    assigned_official=item["assigned_official"] or "Unassigned",
                    proposed_solution=solution, maintenance_team=team.strip() or "Unassigned",
                    expected_repair_date=due.isoformat() if due else None,
                    evidence=evidence, changed_by=who.strip())
                _saved(f"Maintenance plan for {_code(item)} saved.")
    if item["status"] == "Resolved":
        st.success(f"Completed {item['actual_completion_date'] or 'on an unrecorded date'}.")
        return
    with st.form(f"complete_{item['id']}"):
        st.markdown("**Finish the repair**")
        c1, c2 = st.columns(2)
        done = c1.date_input("Completed on", date.today())
        who = c2.text_input("Your name", key=f"who_done_{item['id']}")
        evidence = st.text_area("Evidence of the repair", item["evidence"] or "")
        if st.form_submit_button("Mark repaired and resolve"):
            if not who.strip() or not evidence.strip():
                st.error("Enter your name and the evidence of the repair.")
            else:
                service.complete_maintenance(
                    item["id"], actual_completion_date=done.isoformat(), evidence=evidence,
                    changed_by=who.strip())
                _saved(f"{_code(item)} resolved.")


def _queue(service: IncidentService, items: list[dict]) -> None:
    if not items:
        st.info("No incidents yet. The monitor opens them, or you can add one yourself.")
        return
    c1, c2, c3 = st.columns([1, 1, 2])
    status = c1.selectbox("Status", ["All", "Open", *INCIDENT_STATUSES])
    severity = c2.selectbox("Severity", ["All", *SEVERITIES])
    search = c3.text_input("Search", placeholder="Title, pipe or node").strip().lower()
    shown = [
        i for i in items
        if (status == "All" or i["status"] == status or (status == "Open" and i["status"] != "Resolved"))
        and (severity == "All" or i["severity"] == severity)
        and search in f"{i['title']} {i['pipe_id']} {i['node_id']} {_code(i)}".lower()
    ]
    if not shown:
        st.warning("No incident matches these filters.")
        return
    today = date.today()
    late = lambda i: i["status"] != "Resolved" and (_as_date(i["expected_repair_date"]) or today) < today
    st.dataframe(
        pd.DataFrame([{
            "Incident": _code(i), "Status": i["status"], "Severity": i["severity"],
            "Title": i["title"], "Pipe": i["pipe_id"], "Area": i["zone"], "Crew": i["assigned_to"],
            "Repair due": (i["expected_repair_date"] or "") + (" (late)" if late(i) else ""),
            "Detected": i["detected_at"],
        } for i in shown]),
        hide_index=True, width="stretch",
    )
    by_id = {i["id"]: i for i in shown}
    chosen = st.selectbox("Open an incident", by_id,
                          format_func=lambda n: f"{_code(by_id[n])}: {by_id[n]['title']}")
    item = by_id[chosen]
    logs = service.get_logs(chosen)
    render_card(
        f"{_code(item)}: {item['title']}", item["description"] or "No description.",
        f"{item['status']} | Pipe {item['pipe_id']} | Node {item['node_id']} | {item['zone']} | "
        f"Source: {item['source']}",
        item["severity"],
    )
    st.download_button("Download report", incident_report_html(item, logs),
                       f"{_code(item)}_report.html", "text/html")
    left, right = st.columns([1.3, 1], gap="large")
    with left:
        update, plan = st.tabs(["Update", "Maintenance"])
        with update:
            _update_form(service, item)
        with plan:
            _maintenance_form(service, item)
    with right:
        st.markdown("**History**")
        for log in reversed(logs):
            render_card(log["action"].replace("_", " ").capitalize(), log["note"] or "",
                        f"{log['created_at']} by {log['changed_by'] or 'System'}")


def _new(data: WaterNetworkDataService, service: IncidentService) -> None:
    meta = data.get_sensor_metadata()
    meta = meta[meta["sensor_type"] != "demand"].set_index("element_id")
    near = st.selectbox("Nearest sensor", [None, *meta.index],
                        format_func=lambda s: s or "Not known")
    with st.form(f"new_{near}"):
        c1, c2 = st.columns(2)
        title = c1.text_input("Title")
        severity = c2.selectbox("Severity", SEVERITIES, 2)
        pipe = c1.text_input("Pipe, if known", help="For example p257")
        area = meta.loc[near, "zone"] if near else "Not known"
        c2.text_input("Area", area, disabled=True)
        crew = c1.selectbox("Field crew", CREWS)
        loss = c2.number_input("Estimated loss (L/s), 0 if unknown", 0.0, 200.0, 0.0, step=0.5)
        description = st.text_area("What was seen")
        if near:
            st.caption(f"Pipes joined to {near} in the network model: {meta.loc[near, 'linked_pipe']}")
        who = st.text_input("Your name")
        if st.form_submit_button("Create incident", type="primary"):
            from services.network_service import pipe_table

            if not title.strip() or not who.strip():
                st.error("Enter a title and your name.")
            elif pipe.strip() and pipe.strip() not in pipe_table().index:
                st.error(f"There is no pipe {pipe.strip()} in the L-Town model.")
            else:
                new_id = service.create_manual_incident(
                    title=title, description=description, pipe_id=pipe.strip(),
                    node_id=meta.loc[near, "node_id"] if near else "", zone=area,
                    severity=severity, estimated_loss_lps=loss, assigned_to=crew,
                    created_by=who.strip())
                _saved(f"INC-{new_id:04d} created.")


def _reports(service: IncidentService, items: list[dict]) -> None:
    if not items:
        st.info("Nothing to report yet.")
        return
    table = pd.DataFrame(items)
    counts = table.groupby(["status", "severity"]).size().reset_index(name="count")
    fig = px.bar(
        counts, x="status", y="count", color="severity", text="count",
        color_discrete_map=RISK_COLORS,
        category_orders={"status": INCIDENT_STATUSES, "severity": SEVERITIES},
        labels={"status": "", "count": "Incidents", "severity": ""},
    )
    fig.update_traces(marker_line=dict(color="#112240", width=2), width=0.45)
    fig.update_yaxes(dtick=max(1, len(items) // 6))
    st.plotly_chart(style_figure(fig, 340), width="stretch")
    c1, c2 = st.columns(2)
    c1.download_button("Download incidents (CSV)", table.to_csv(index=False).encode("utf-8"),
                       "aquaguard_incidents.csv", "text/csv", width="stretch")
    c2.download_button("Download full history (CSV)",
                       pd.DataFrame(service.get_all_logs()).to_csv(index=False).encode("utf-8"),
                       "aquaguard_history.csv", "text/csv", width="stretch")


def render_incident_management(data: WaterNetworkDataService, incidents: IncidentService) -> None:
    render_page_header("Incidents", "Record a problem, assign it, plan the repair and close it.")
    if message := st.session_state.pop("incident_saved", None):
        st.success(message)
    items, summary = incidents.list_incidents(), incidents.get_summary()
    urgent = sum(i["severity"] in ("High", "Critical") and i["status"] != "Resolved" for i in items)
    cards = [("Open", str(summary["open"]), f"{urgent} high or critical"),
             ("Resolved", str(summary["resolved"]), f"Of {summary['total']} in total"),
             ("Loss entered on open incidents", f"{summary['active_estimated_loss_lps']:.1f} L/s",
              "Typed in by operators, not measured")]
    for column, card in zip(st.columns(3), cards):
        with column:
            render_kpi_card(*card)
    queue, new, reports = st.tabs(["Incidents", "New incident", "Reports"])
    with queue:
        _queue(incidents, items)
    with new:
        _new(data, incidents)
    with reports:
        _reports(incidents, items)
