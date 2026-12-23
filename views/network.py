from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from services.data_service import WaterNetworkDataService
from services.hydraulics import (
    MIN_SERVICE_PRESSURE_M, RELIABLE_LEAK_M3H, rank_leak_locations, what_if,
)
from services.incident_service import IncidentService
from services.network_service import node_positions, pipe_distance_m, pipe_table, sensor_table, topology
from utils.constants import AREA_COLORS, SERIES_COLORS
from utils.ui_components import GRID, INK, render_data_banner, render_kpi_card, render_page_header, style_figure

MATCH_SCALE = [[0, "#0f4a96"], [0.5, "#338ced"], [1, "#cce3fd"]]
CHANGE_SCALE = [[0, "#eb6263"], [0.5, "#5a6b82"], [1, "#338ced"]]


def _pipe_lines(pipes: pd.DataFrame, name: str, color: str, width: float, legend: bool = True) -> go.Scatter:
    where = node_positions()
    xs, ys = [], []
    for start, end in zip(pipes["start"], pipes["end"]):
        xs += [where[start][0], where[end][0], None]
        ys += [where[start][1], where[end][1], None]
    return go.Scatter(x=xs, y=ys, mode="lines", name=name, hoverinfo="skip",
                      line=dict(color=color, width=width), showlegend=legend)


def _finish_map(fig: go.Figure, legend: bool = True) -> go.Figure:
    style_figure(fig, 600, legend)
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False, scaleanchor="x")
    return fig


def _network_map(sensors: pd.DataFrame) -> go.Figure:
    pipes = pipe_table()
    fig = go.Figure()
    for area in ("Area A", "Area B", "Area C"):
        fig.add_trace(_pipe_lines(pipes[pipes["area"] == area], f"{area} pipes", AREA_COLORS[area], 2))
    fig.add_scatter(
        x=sensors["x_coord"], y=sensors["y_coord"], mode="markers", name="Sensors",
        marker=dict(size=10, color=INK, line=dict(width=2, color="#112240")),
        customdata=sensors[["element_id", "sensor_type", "zone", "linked_pipe"]],
        hovertemplate="<b>%{customdata[0]}</b> (%{customdata[1]})<br>%{customdata[2]}"
                      "<br>Pipes: %{customdata[3]}<extra></extra>",
    )
    return _finish_map(fig)


def _node_map(values: pd.Series, title: str, scale: list, low: float, high: float) -> go.Figure:
    where = node_positions()
    fig = go.Figure(_pipe_lines(pipe_table(), "Pipes", GRID, 1.5, legend=False))
    fig.add_scatter(
        x=[where[n][0] for n in values.index], y=[where[n][1] for n in values.index],
        mode="markers", text=values.index, customdata=values, showlegend=False,
        marker=dict(size=8, color=values, colorscale=scale, cmin=low, cmax=high,
                    colorbar=dict(title=title, thickness=12)),
        hovertemplate="<b>%{text}</b><br>%{customdata:.2f}<extra></extra>",
    )
    return fig


def _overview() -> None:
    parts = topology()
    counts = [("Pipes", "pipes"), ("Junctions", "junctions"), ("Reservoirs", "reservoirs"),
              ("Tanks", "tanks"), ("Pumps", "pumps"), ("Valves", "valves")]
    for column, (label, key) in zip(st.columns(6), counts):
        column.metric(label, len(parts[key]))
    sensors = sensor_table()
    if not st.toggle("Include the 82 customer meters"):
        sensors = sensors[sensors["sensor_type"] != "demand"]
    st.plotly_chart(_network_map(sensors), width="stretch")
    st.caption(
        "Positions, pipes and connections are read from L-TOWN.inp. An area is a part of the "
        "network separated by a valve or the pump."
    )
    with st.expander("Sensor list"):
        st.dataframe(
            sensors[["element_id", "sensor_type", "unit", "zone", "linked_pipe", "node_id"]],
            hide_index=True, width="stretch",
        )


def _location(data: WaterNetworkDataService) -> None:
    st.write(
        "Choose when a suspected leak began. AquaGuard compares night pressure before and after "
        "that moment with a simulated leak at every junction, then ranks the pipes."
    )
    leaks = data.leaks[data.leaks["start_time"] >= data.telemetry.index[0] + pd.Timedelta(days=7)]
    known = {f"{r.location_id}: began {r.start_time:%d %b %H:%M}, up to {r.flow_value:.0f} m³/h": r
             for r in leaks.itertuples()}
    choice = st.selectbox("Start from", ["My own date and time", *known], key=f"leak_{data.year}")
    truth = known.get(choice)
    if truth is not None:
        start, after = truth.start_time, truth.half_size_time
        if after > start:
            st.caption(f"This leak grew slowly, so its effect is measured from {after:%d %b %Y}.")
    else:
        c1, c2 = st.columns(2)
        first, last = data.telemetry.index[0].date(), data.telemetry.index[-1].date()
        day = c1.date_input("Day", value=dt.date(data.year, 10, 26), min_value=first + dt.timedelta(days=7),
                            max_value=last, key=f"event_day_{data.year}")
        clock = c2.time_input("Time", value=dt.time(2, 0), step=300)
        start = after = pd.Timestamp(dt.datetime.combine(day, clock))

    try:
        found = rank_leak_locations(data.telemetry, start, after)
    except ValueError as problem:
        st.warning(str(problem))
        return
    ranking, best = found["ranking"], found["ranking"].iloc[0]
    cards = [
        ("Best match", best["pipe_id"], f"Node {best['node_id']}, {best['area']}"),
        ("Match with the leak pattern", f"{best['match']:.2f}", "1.00 is a perfect match"),
        ("Leak size that fits", f"{max(found['leak_size_m3h'], 0):.0f} m³/h",
         f"From {found['nights_used']} night(s) after the event"),
    ]
    if truth is not None:
        distance = pipe_distance_m(found["best_node"], truth.location_id)
        cards.append(("Distance to the real leak",
                      "Different area" if distance is None else f"{distance:.0f} m",
                      f"The leak was on {truth.location_id}"))
    for column, card in zip(st.columns(len(cards)), cards):
        with column:
            render_kpi_card(*card)
    if found["weak"]:
        st.warning(
            f"The pressure change is weak or does not look like a leak. Below about "
            f"{RELIABLE_LEAK_M3H:.0f} m³/h this ranking is usually wrong."
        )

    top = found["node_match"].sort_values().clip(lower=0)
    fig = _node_map(top, "Match", MATCH_SCALE, 0, 1)
    leaders = pipe_table().loc[ranking["pipe_id"].head(10)]
    fig.add_trace(_pipe_lines(leaders, "Ten best pipes", SERIES_COLORS[1], 5))
    if truth is not None:
        fig.add_trace(_pipe_lines(pipe_table().loc[[truth.location_id]], "Real leak", INK, 6))
    st.plotly_chart(_finish_map(fig), width="stretch")
    st.dataframe(
        ranking.head(10).rename(columns={
            "rank": "Rank", "pipe_id": "Pipe", "node_id": "Nearest node", "area": "Area",
            "match": "Match", "length_m": "Length (m)"}).round(3),
        hide_index=True, width="stretch",
    )
    st.caption(
        "This narrows down where to look. It always names a best pipe, even when there is no leak, "
        "so use it only after an alert. Its measured accuracy is on the Model results page."
    )


@st.cache_data(show_spinner="Solving the network", max_entries=50)
def _solve(**changes):
    return what_if(**changes)


def _what_if() -> None:
    st.write("Change the network and see what happens to pressure. This is a simulation, not a reading.")
    pipes = pipe_table()
    names = pipes.index[pipes["area"] != "Inlet"].tolist()
    with st.form("what_if"):
        c1, c2, c3, c4, c5 = st.columns(5)
        hour = c1.slider("Hour of day", 0, 23, 8)
        demand = c2.slider("Demand (% of normal)", 50, 200, 100, step=10)
        leak_pipe = c3.selectbox("Leak on pipe", [None, *names], index=names.index("p369") + 1, format_func=lambda p: p or "None")
        leak = c4.number_input("Leak size (m³/h)", 0.0, 200.0, 30.0, step=5.0)
        closed = c5.selectbox("Closed pipe", [None, *pipes.index], format_func=lambda p: p or "None")
        st.form_submit_button("Run simulation", type="primary")
    try:
        result = _solve(hour=hour, demand_multiplier=demand / 100, leak_pipe=leak_pipe,
                        leak_m3h=leak if leak_pipe else 0.0, closed_pipe=closed)
    except Exception as problem:
        st.error(f"The hydraulic model could not solve this case: {problem}")
        return
    nodes = result["nodes"]
    served = nodes[~nodes["cut_off"]]
    cards = [
        ("Largest pressure drop", f"{max(-served['change_m'].min(), 0.0):.1f} m",
         f"At {served['change_m'].idxmin()}" if served["change_m"].min() < -0.05 else "No drop"),
        (f"Junctions under {MIN_SERVICE_PRESSURE_M:.0f} m", str(int(nodes["low"].sum())), "Low pressure"),
        ("Junctions without water", str(int(nodes["cut_off"].sum())), "Cut off in this case"),
        ("Water entering", f"{result['inflow_scenario']:.0f} m³/h",
         f"Normally {result['inflow_normal']:.0f} m³/h"),
    ]
    for column, card in zip(st.columns(4), cards):
        with column:
            render_kpi_card(*card)
    limit = max(float(np.abs(served["change_m"]).max()), 0.5)
    fig = _node_map(served["change_m"], "Change (m)", CHANGE_SCALE, -limit, limit)
    cut = nodes.index[nodes["cut_off"]]
    if len(cut):
        where = node_positions()
        fig.add_scatter(x=[where[n][0] for n in cut], y=[where[n][1] for n in cut], mode="markers",
                        name="No water", text=cut, hovertemplate="<b>%{text}</b><br>No water<extra></extra>",
                        marker=dict(symbol="x", size=9, color=INK))
    st.plotly_chart(_finish_map(fig, legend=len(cut) > 0), width="stretch")
    st.caption("One moment is solved, with tank T1 at its starting level of 3.5 m.")


def render_network(data: WaterNetworkDataService, incidents: IncidentService) -> None:
    render_page_header("Network and leaks", "The L-Town hydraulic model, leak location and what-if tests.")
    render_data_banner(data.get_data_source_banner())
    view = st.segmented_control(
        "View", ["Map", "Find a leak", "What if"], default="Map", label_visibility="collapsed"
    )
    if view == "Find a leak":
        _location(data)
    elif view == "What if":
        _what_if()
    else:
        _overview()
