from __future__ import annotations

import datetime as dt
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from services.data_service import WaterNetworkDataService
from services.incident_service import IncidentService
from services.monitor_service import Monitor, read_new_rows, write_sample_rows
from services.notification_service import NotificationService
from utils.constants import LIVE_FILE, SAMPLE_FEED_FILE, SERIES_COLORS
from utils.ui_components import render_card, render_kpi_card, render_page_header, style_figure

READINGS_PER_STEP = 3  # few enough to finish well inside the second between updates
REPLAY, LIVE = "Replay a past period", "Watch the live file"
SAMPLE, OWN = "Built-in sample feed", "My own sensor program"
SAMPLE_HOURS = 12
# The hour before the start is added, because the first score needs an hour of readings.
# 2018 leads into the first anomaly after the model's training period.
DEFAULT_START = {2018: pd.Timestamp("2018-10-26 20:00"), 2019: pd.Timestamp("2019-01-14 20:00")}


def _period(data: WaterNetworkDataService, begin: pd.Timestamp, hours: float) -> pd.DataFrame:
    return data.telemetry.loc[begin - pd.Timedelta(hours=1): begin + pd.Timedelta(hours=hours)]


def _short(path) -> str:
    return path.relative_to(path.parents[2]).as_posix()


def _start(source: str, incidents: IncidentService, notify: bool, record: bool, **state) -> None:
    notifier = NotificationService(incidents.db)
    replay, sample = source == REPLAY, "rows" in state and source == LIVE
    names = {REPLAY: "Replay of historical data",
             LIVE: "Sample live feed (historical data)" if sample else "Live readings"}
    st.session_state["monitor"] = {
        "engine": Monitor(
            source=names[source],
            run_id=f"replay-{datetime.now():%Y%m%d%H%M%S}" if replay
            else f"sample-{datetime.now():%Y%m%d%H%M%S}" if sample else "live",
            notifier=notifier if notify else None,
            incidents=incidents if record else None,
            quiet_hours=notifier.settings.quiet_hours,
        ),
        "source": source, "running": True, "readings": [], "error": "", **state,
    }


def _advance(run: dict, data: WaterNetworkDataService) -> None:
    if run["source"] == REPLAY:
        rows = run["rows"].iloc[run["position"]: run["position"] + READINGS_PER_STEP]
        run["position"] += len(rows)
        if run["position"] >= len(run["rows"]):
            run["running"] = False
    else:
        sample = "rows" in run
        try:
            if sample:
                new = run["rows"].iloc[run["position"]: run["position"] + READINGS_PER_STEP]
                if len(new):
                    write_sample_rows(run["file"], new, start_file=run["position"] == 0)
                    run["position"] += len(new)
            rows = read_new_rows(run["file"], run["last"]).head(READINGS_PER_STEP)
            run["error"] = ""
        except (OSError, ValueError) as problem:
            run["error"] = f"Could not read the live file: {problem}"
            return
        if len(rows):
            run["last"] = rows.index[-1]
        elif sample and run["position"] >= len(run["rows"]):
            run["running"] = False
    for timestamp, values in rows.iterrows():
        run["readings"].append(run["engine"].process(timestamp, values))


def _show(run: dict) -> None:
    readings = run["readings"]
    if run["error"]:
        st.error(run["error"])
    if not readings:
        if run["error"]:
            return
        if run["source"] == LIVE and "rows" not in run:
            file = run["file"]
            state = ("has no complete rows yet" if file.is_file() else "does not exist yet")
            st.warning(
                f"Nothing to check: `{_short(file)}` {state}. This page looks again every second and "
                "starts by itself when your sensor program adds a row. If you have no such program, "
                "press Stop and choose the built-in sample feed."
                if run["running"] else f"Stopped. `{_short(file)}` {state}."
            )
        else:
            st.info("Starting. The first reading appears in a moment.")
        return
    latest = readings[-1]
    scored = [r for r in readings if r.risk_level]
    events = [e for r in readings for e in r.events]
    cards = [
        ("Reading time", f"{latest.timestamp:%d %b %H:%M}", f"{len(readings):,} readings checked"),
        ("Leakage risk", f"{latest.risk_score:.0f} / 100" if latest.risk_level else "Collecting",
         latest.risk_level or "One hour of readings is needed first"),
        ("Sensor pattern", "Unusual" if latest.is_anomaly else "Normal" if latest.risk_level else "Collecting",
         "Anomaly detector"),
        ("Alerts raised", str(len(events)), "In this run"),
    ]
    for column, card in zip(st.columns(4), cards):
        with column:
            render_kpi_card(*card)
    if "rows" in run:
        st.progress(run["position"] / len(run["rows"]))
    if scored:
        shown = scored[-576:]
        fig = go.Figure(go.Scatter(
            x=[r.timestamp for r in shown], y=[r.risk_score for r in shown], mode="lines",
            name="Risk score", line=dict(color=SERIES_COLORS[0], width=2), hovertemplate="%{y:.0f}",
        ))
        odd = [r for r in shown if r.is_anomaly]
        if odd:
            fig.add_scatter(
                x=[r.timestamp for r in odd], y=[r.risk_score for r in odd], mode="markers",
                name="Unusual sensor pattern", marker=dict(color=SERIES_COLORS[1], size=9),
                hovertemplate="Unusual pattern",
            )
        fig.update_yaxes(range=[0, 100], title="Risk score")
        fig.update_layout(hovermode="x unified")
        st.plotly_chart(style_figure(fig, 300, legend=bool(odd)), width="stretch", key="monitor_chart")
    for reading in [r for r in readings if r.problem][-3:]:
        st.warning(f"{reading.timestamp:%d %b %H:%M}: {reading.problem}")
    for event in reversed(events[-10:]):
        render_card(event.title, event.summary, f"{event.detected_at:%d %b %Y %H:%M}", event.severity)


def render_monitor(data: WaterNetworkDataService, incidents: IncidentService) -> None:
    render_page_header(
        "Monitor", "Checks readings one at a time, as they arrive, and raises an alert at once."
    )
    run = st.session_state.get("monitor")
    running = bool(run and run["running"])

    source = st.radio("Readings from", [REPLAY, LIVE], horizontal=True, disabled=running)
    if source == REPLAY:
        c1, c2, c3 = st.columns(3)
        day = c1.date_input("Start day", value=DEFAULT_START[data.year].date(), min_value=data.telemetry.index[0].date(),
                            max_value=data.telemetry.index[-1].date(), disabled=running,
                            key=f"replay_day_{data.year}")
        clock = c2.time_input("Start time", value=dt.time(20, 0), step=3600, disabled=running)
        hours = c3.number_input("Hours to replay", 2, 168, 8, disabled=running)
    else:
        feed = st.radio("Who adds the readings", [SAMPLE, OWN], horizontal=True, disabled=running,
                        index=1 if LIVE_FILE.is_file() else 0)
        if feed == SAMPLE:
            st.write(
                f"Past benchmark readings are added to `{_short(SAMPLE_FEED_FILE)}` while the monitor "
                "watches that file, so you can see live monitoring work. A quarter of an hour of "
                "readings arrives every second. These are not real sensors."
            )
        else:
            st.write(
                f"Your program must add a row every five minutes to `{_short(LIVE_FILE)}` in the "
                "AquaGuard folder. Scores start after 13 readings, which is one hour of data."
            )
            st.download_button(
                "Download an example file", data.telemetry.head(24).to_csv().encode("utf-8"),
                "readings.csv", "text/csv",
            )
    settings = NotificationService(incidents.db).settings
    c1, c2 = st.columns(2)
    notify = c1.checkbox("Send alert messages", value=True, disabled=running)
    record = c2.checkbox("Open an incident for each alert", value=True, disabled=running)
    if notify:
        if settings.mode == "live":
            st.warning("Live mode: alerts from this run go to the real recipients in .env.")
        else:
            st.caption("Test mode: messages are written to the alert log and nothing is sent.")

    b1, b2, _ = st.columns([1, 1, 4])
    if b1.button("Start", type="primary", disabled=running, width="stretch"):
        if source == REPLAY:
            begin = pd.Timestamp(dt.datetime.combine(day, clock))
            _start(source, incidents, notify, record, rows=_period(data, begin, hours), position=0)
        elif feed == SAMPLE:
            _start(source, incidents, notify, record, file=SAMPLE_FEED_FILE, last=None, position=0,
                   rows=_period(data, DEFAULT_START[data.year], SAMPLE_HOURS))
        else:
            _start(source, incidents, notify, record, file=LIVE_FILE, last=None)
        st.rerun()
    if b2.button("Stop", disabled=not running, width="stretch"):
        run["running"] = False
        st.rerun()

    @st.fragment(run_every=1.0 if running else None)
    def live_view() -> None:
        current = st.session_state.get("monitor")
        if not current:
            return
        # Drawn before the slower scoring, so the page does not go dim on every update.
        _show(current)
        if current["running"]:
            _advance(current, data)
            if not current["running"]:
                st.rerun()

    live_view()
    if running:
        st.caption("Keep this page open while it runs. To watch without the web page, run monitor.py.")
