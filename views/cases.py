"""Who is handling each incident, what they have done and where it stands now."""
from __future__ import annotations

from datetime import date, datetime
from html import escape

import pandas as pd
import streamlit as st

from services.data_service import WaterNetworkDataService
from services.hydraulics import rank_leak_locations
from services.incident_service import IncidentService
from services.network_service import pipe_table
from services.notification_service import NotificationService
from services.pipeline import processed_path
from utils.constants import INCIDENT_STATUSES, SERIES_COLORS, YEARS
from utils.ui_components import MUTED, render_card, render_kpi_card, render_page_header
from views.incidents import _as_date, _code
from views.network import MATCH_SCALE, _finish_map, _node_map, _pipe_lines

ACTIONS = ["Case reviewed", "Site inspected", "Crew sent", "Valve closed or area isolated",
           "Residents informed", "Repair approved", "Repair under way", "Repair checked", "Other"]
NOBODY = "Unassigned"


def _saved(text: str) -> None:
    st.session_state["case_saved"] = text
    st.rerun()


def _officer(case: dict) -> str:
    return case["assigned_official"] or NOBODY


def _is_open(case: dict) -> bool:
    return case["status"] != "Resolved"


def _is_late(case: dict) -> bool:
    due = _as_date(case["expected_repair_date"])
    return _is_open(case) and due is not None and due < date.today()


def _days_open(case: dict) -> int | None:
    start = _as_date(case["opened_at"])
    end = date.today() if _is_open(case) else _as_date(case["resolved_at"])
    return (end - start).days if start and end else None


def _last_action(case: dict) -> str:
    log = case["last_log"]
    return (log["note"] or log["action"].replace("_", " ").capitalize()) if log else "Nothing recorded"


def _stage_row(stages: list[tuple[str, bool, str]]) -> None:
    for column, (name, reached, when) in zip(st.columns(len(stages)), stages):
        text = (when[:16] or "Time not recorded") if reached else "Not yet"
        column.markdown(
            f'<div class="ag-card" style="padding:10px 8px;min-height:104px"><div>{"✓" if reached else "○"}</div>'
            f'<strong style="font-size:.8rem">{escape(name.removeprefix("Under "))}</strong>'
            f'<div style="color:{MUTED};font-size:.8rem">{escape(text)}</div></div>',
            unsafe_allow_html=True,
        )


def _email_officer(service: IncidentService, case: dict, officer: dict, note: str, who: str) -> str:
    lines = [
        f"{officer['name']}, {who} has assigned {_code(case)} to you.", "",
        f"Problem: {case['title']}", f"Severity: {case['severity']}", f"Status: {case['status']}",
        f"Pipe: {case['pipe_id']}", f"Detected: {case['detected_at'] or 'Not recorded'}",
        f"Source: {case['source']}",
        f"Repair due: {case['expected_repair_date'] or 'Not set'}",
    ]
    if note.strip():
        lines += ["", f"Instruction: {note.strip()}"]
    lines += ["", case["description"] or ""]
    result = NotificationService(service.db).email_person(
        f"assign-{case['id']}-{datetime.now():%Y%m%d%H%M%S}", officer["email"],
        f"AquaGuard: {_code(case)} is assigned to you", "\n".join(lines).strip())
    return {"sent": "The officer was emailed.", "test": "Test mode: the email was only written to the log."}.get(
        result["status"], f"The email was not sent: {result['detail']}")


@st.cache_data(show_spinner="Comparing the pressure change with a leak at every junction", max_entries=20)
def _likely_location(detected_at: str) -> dict:
    moment = pd.Timestamp(detected_at)
    return rank_leak_locations(pd.read_parquet(processed_path(moment.year, "telemetry")), moment)


def _where_to_look(service: IncidentService, case: dict) -> None:
    moment = pd.to_datetime(case["detected_at"], errors="coerce")
    if pd.isna(moment) or moment.year not in YEARS:
        st.info("This needs stored sensor readings from around the alert. They exist for alerts from the "
                "2018 and 2019 data, not for this incident.")
        return
    st.write("Compares pressure on the 7 nights before the alert with the nights after it, and ranks the "
             "pipes where a leak would explain the change.")
    key = f"look_{case['id']}"
    if st.button("Suggest where to look", key=f"button_{key}"):
        st.session_state[key] = True
    if not st.session_state.get(key):
        return
    try:
        found = _likely_location(case["detected_at"])
    except ValueError as problem:
        st.warning(str(problem))
        return
    pipes = found["ranking"].head(10)
    best = pipes.iloc[0]
    st.markdown(f"**Start near {best['pipe_id']}** in {best['area']} (match {best['match']:.2f} of 1.00)")
    if found["weak"]:
        st.warning("This is a weak suggestion. The pressure change is small, so the real leak may be "
                   "somewhere else, or there may be no new leak.")
    fig = _node_map(found["node_match"].sort_values().clip(lower=0), "Match", MATCH_SCALE, 0, 1)
    fig.add_trace(_pipe_lines(pipe_table().loc[pipes["pipe_id"]], "Ten best pipes", SERIES_COLORS[1], 5))
    st.plotly_chart(_finish_map(fig).update_traces(marker_size=6, selector=dict(mode="markers")), width="stretch", key=f"map_{key}")
    st.caption("In tests on 2019, 5 of 8 larger leaks were within 300 m of the best match, and 2 of 11 "
               "smaller ones. Those tests knew when the leak began. An alert can come later.")
    if st.button("Save this to the case", key=f"save_{key}"):
        strength = "Weak suggestion" if found["weak"] else "Suggestion"
        service.add_note(
            case["id"], f"{strength}: look near {', '.join(pipes['pipe_id'].head(3))} ({best['area']}). "
            "Estimated from pressure, not confirmed.", "AquaGuard", action="LOCATION_SUGGESTED")
        _saved(f"Suggested location saved to {_code(case)}.")


def _assign_form(service: IncidentService, case: dict) -> None:
    officers = service.officers()
    names = [f"{o['name']}, {o['post']}, {o['authority']}" for o in officers]
    current = next((n for n, o in enumerate(officers) if o["name"] == _officer(case)
                    and o["authority"] == case["authority"]), None)
    with st.form(f"assign_{case['id']}"):
        chosen = st.selectbox("Officer", range(len(names)), current, format_func=names.__getitem__,
                              placeholder="Choose an officer")
        note = st.text_input("Instruction or reason (optional)")
        tell = st.checkbox("Email the officer, if an address is listed for them", value=True)
        who = st.text_input("Your name")
        if st.form_submit_button("Assign", type="primary"):
            if chosen is None or not who.strip():
                st.error("Choose an officer and enter your name.")
            else:
                officer = officers[chosen]
                service.assign_officer(case["id"], officer=officer["name"], note=note,
                                       authority=officer["authority"], changed_by=who.strip())
                text = f"{_code(case)} is now with {officer['name']}."
                if tell and officer.get("email"):
                    text += " " + _email_officer(service, case, officer, note, who.strip())
                _saved(text)


def _action_form(service: IncidentService, case: dict) -> None:
    with st.form(f"action_{case['id']}"):
        c1, c2 = st.columns(2)
        action = c1.selectbox("What was done", ACTIONS)
        known = case["status"] in INCIDENT_STATUSES
        status = c2.selectbox("Status now", INCIDENT_STATUSES,
                              INCIDENT_STATUSES.index(case["status"]) if known else 0)
        note = st.text_area("Details")
        who = st.text_input("Done by", "" if _officer(case) == NOBODY else _officer(case))
        if st.form_submit_button("Save action", type="primary"):
            closing = status == "Resolved" and _is_open(case)
            if not who.strip():
                st.error("Enter who did this.")
            elif (closing or action == "Other") and not note.strip():
                st.error("Enter the details, so others can see how it was handled.")
            else:
                service.record_action(case["id"], action, note, who.strip(), status)
                _saved(f"Action saved for {_code(case)}.")


def _board(service: IncidentService, cases: list[dict]) -> None:
    if not cases:
        st.info("No incidents yet. The monitor opens them, or you can add one on the Incidents page.")
        return
    c1, c2 = st.columns(2)
    officer = c1.selectbox("Handled by", ["Everyone", *sorted({_officer(c) for c in cases})])
    status = c2.selectbox("Current status", ["Open", "All", *INCIDENT_STATUSES])
    shown = [c for c in cases if officer in ("Everyone", _officer(c))
             and (status in ("All", c["status"]) or (status == "Open" and _is_open(c)))]
    if not shown:
        st.warning("No incident matches these filters.")
        return
    st.dataframe(
        pd.DataFrame([{
            "Incident": _code(c), "Officer": _officer(c), "Status": c["status"],
            "Last action": _last_action(c), "Authority": c["authority"] or NOBODY,
            "Problem": c["title"], "Severity": c["severity"], "Last change": (c["updated_at"] or "")[:16],
            "Days open": _days_open(c),
            "Repair due": (c["expected_repair_date"] or "Not set") + (" (late)" if _is_late(c) else ""),
        } for c in shown]),
        hide_index=True, width="stretch",
        column_config={"Incident": st.column_config.Column(width=80),
                       "Officer": st.column_config.Column(width=190),
                       "Status": st.column_config.Column(width=130),
                       "Last action": st.column_config.Column(width=240)},
    )
    by_id = {c["id"]: c for c in shown}
    chosen = st.selectbox("Open a case", by_id,
                          format_func=lambda n: f"{_code(by_id[n])}: {by_id[n]['title']}")
    case, logs = by_id[chosen], service.get_logs(chosen)
    render_card(
        f"{_code(case)}: {case['title']}", f"Last action: {_last_action(case)}",
        f"{case['status']} | Officer: {_officer(case)} | Authority: {case['authority'] or NOBODY} | "
        f"Team: {case['maintenance_team'] or NOBODY}", case["severity"],
    )
    _stage_row(service.stages(case, logs))
    left, right = st.columns([1.3, 1], gap="large")
    with left:
        action, assign = st.tabs(["Record an action", "Assign an officer"])
        with action:
            _action_form(service, case)
        with assign:
            _assign_form(service, case)
    with right:
        st.markdown("**What has been done**")
        for log in reversed(logs):
            render_card(log["action"].replace("_", " ").capitalize(), log["note"] or "",
                        f"{log['created_at']} by {log['changed_by'] or 'System'}")
        if not logs:
            st.caption("Nothing recorded.")
    st.subheader("Where to look")
    _where_to_look(service, case)


def _officers(service: IncidentService) -> None:
    st.dataframe(
        pd.DataFrame(service.officers()).reindex(columns=["name", "post", "authority", "email"]).fillna("").rename(
            columns={"name": "Officer", "post": "Post", "authority": "Authority", "email": "Email"}),
        hide_index=True, width="stretch",
    )
    with st.form("new_officer", clear_on_submit=False):
        c1, c2 = st.columns(2)
        name, post = c1.text_input("Name"), c2.text_input("Post")
        authority = c1.text_input("Authority or department")
        email = c2.text_input("Email (optional)", help="Used to tell the officer when a case is assigned")
        if st.form_submit_button("Add officer", type="primary"):
            try:
                service.add_officer(name, post, authority, email)
            except ValueError as problem:
                st.error(str(problem))
            else:
                _saved(f"{name.strip()} added.")


def render_cases(data: WaterNetworkDataService, incidents: IncidentService) -> None:
    render_page_header("Case tracking", "Who is handling each incident, what they did and where it stands now.")
    if message := st.session_state.pop("case_saved", None):
        st.success(message)
    if not incidents.db.get_officers():
        st.info("The officers and authorities marked (demo) are examples, not real people or offices. "
                "They leave the list when you add your own on the Officers tab.")
    cases = incidents.cases()
    active = [c for c in cases if _is_open(c)]
    cards = [
        ("Open cases", str(len(active)), f"Of {len(cases)} in total"),
        ("No officer yet", str(sum(_officer(c) == NOBODY for c in active)), "Open cases to assign"),
        ("In progress", str(sum(c["status"] != "Pending" for c in active)), "Investigation or repair"),
        ("Repair late", str(sum(_is_late(c) for c in active)), "Past the expected date"),
    ]
    for column, card in zip(st.columns(4), cards):
        with column:
            render_kpi_card(*card)
    board, officers = st.tabs(["Cases", "Officers"])
    with board:
        _board(incidents, cases)
    with officers:
        _officers(incidents)
