from __future__ import annotations

import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from services.data_service import WaterNetworkDataService
from services.incident_service import IncidentService
from utils.constants import SERIES_COLORS
from utils.ui_components import (
    MUTED, render_card, render_data_banner, render_kpi_card, render_page_header, style_figure,
)


def _risk_chart(scores: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> go.Figure:
    window = scores.loc[start:end, "Risk_Score"].resample("1h").mean()
    fig = go.Figure(
        go.Scatter(
            x=window.index, y=window, mode="lines", line=dict(color=SERIES_COLORS[0], width=2),
            hovertemplate="%{x|%d %b %H:%M}<br>Risk score %{y:.0f}<extra></extra>",
        )
    )
    for level, name in ((50, "High"), (75, "Critical")):
        fig.add_hline(
            y=level, line_dash="dot", line_color=MUTED, line_width=1,
            annotation_text=name, annotation_position="top left", annotation_font_color=MUTED,
        )
    fig.update_yaxes(range=[0, 100], title="Risk score (hourly mean)")
    fig.update_layout(hovermode="x")
    return style_figure(fig, 300, legend=False)


def render_dashboard(data: WaterNetworkDataService, incidents: IncidentService) -> None:
    render_page_header("Dashboard", "The state of the L-Town network at the end of a chosen day.")
    render_data_banner(data.get_data_source_banner())

    first, last = data.telemetry.index[0].date(), data.telemetry.index[-1].date()
    day = st.date_input(
        "Day", value=last, min_value=first, max_value=last, key=f"dashboard_day_{data.year}"
    )
    at = pd.Timestamp(dt.datetime.combine(day, dt.time(23, 55)))
    kpis, summary = data.get_network_kpis(at), incidents.get_summary()

    cards = [
        ("Leakage risk", "Not scored" if kpis["risk_score"] is None else f"{kpis['risk_score']:.0f} / 100",
         f"Level: {kpis['risk_level']}"),
        ("Average pressure", f"{kpis['avg_pressure_m']:.1f} m",
         f"Lowest: {kpis['min_pressure_m']:.1f} m at {kpis['min_pressure_sensor']}"),
        ("Water entering", f"{kpis['inflow_m3h']:.0f} m³/h", "Both reservoir inlets"),
        ("Tank T1 level", f"{kpis['tank_level_m']:.2f} m", f"At {kpis['timestamp']:%d %b %Y %H:%M}"),
        ("Open incidents", str(summary["open"]), f"{summary['resolved']} resolved"),
    ]
    for column, card in zip(st.columns(5), cards):
        with column:
            render_kpi_card(*card)

    month = at - pd.Timedelta(days=30)
    left, right = st.columns([1.7, 1], gap="large")
    with left:
        st.subheader("Leakage risk, last 30 days")
        st.plotly_chart(_risk_chart(data.scores, month, at), width="stretch")
    with right:
        st.subheader("Pressure by area")
        st.dataframe(data.get_zone_summary(at), hide_index=True, width="stretch")
        st.caption(
            "Areas come from the network model: tank T1 feeds Area C and valve PRV-3 "
            "separates Area B. Most of the 119 sensors in Area C are customer meters."
        )

    st.subheader("Alerts in these 30 days")
    episodes = data.get_episodes()
    recent = episodes[(episodes["end"] >= month) & (episodes["start"] <= at)]
    if recent.empty:
        st.success("No alerts in this period.")
    for row in recent.head(8).itertuples():
        render_card(
            row.alert,
            f"{row.readings:,} flagged readings, highest risk score {row.peak_risk:.0f}.",
            f"{row.start:%d %b %Y %H:%M} to {row.end:%d %b %Y %H:%M}",
            row.severity,
        )
    if len(recent) > 8:
        st.caption(f"{len(recent) - 8} earlier alerts are not shown.")
    st.caption("An alert is a reason to investigate. It is not proof of a leak and gives no location.")
