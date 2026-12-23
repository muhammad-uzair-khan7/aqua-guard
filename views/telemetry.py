from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from services.data_service import WaterNetworkDataService
from services.incident_service import IncidentService
from utils.constants import SERIES_COLORS
from utils.ui_components import (
    render_data_banner, render_kpi_card, render_page_header, style_figure,
)

TYPES = {"pressure": "Pressure", "flow": "Flow", "water_level": "Tank level", "demand": "Customer demand"}


def _lines(frame: pd.DataFrame, title: str, extra: pd.Series | None = None) -> go.Figure:
    fig = go.Figure()
    for color, column in zip(SERIES_COLORS, frame.columns):
        fig.add_scatter(
            x=frame.index, y=frame[column], mode="lines", name=column.split("_", 1)[1],
            line=dict(color=color, width=2), hovertemplate="%{y:.2f}",
        )
    if extra is not None:
        fig.add_scatter(
            x=extra.index, y=extra, mode="lines", name="1-hour average",
            line=dict(color=SERIES_COLORS[1], width=2), hovertemplate="%{y:.2f}",
        )
    fig.update_layout(hovermode="x unified")
    fig.update_yaxes(title=title)
    return style_figure(fig, 380, legend=len(fig.data) > 1)


def render_telemetry_explorer(data: WaterNetworkDataService, incidents: IncidentService) -> None:
    render_page_header("Sensor readings", "Five-minute readings from all 119 sensors in the network.")
    render_data_banner(data.get_data_source_banner())
    meta = data.get_sensor_metadata().set_index("sensor_id")

    c1, c2, c3 = st.columns([1, 1.4, 1.6])
    kind = c1.selectbox("Type", TYPES, format_func=TYPES.get)
    options = meta.index[meta["sensor_type"] == kind].tolist()
    sensor = c2.selectbox(
        "Sensor", options, format_func=lambda s: f"{meta.loc[s, 'element_id']} ({meta.loc[s, 'zone']})"
    )
    first, last = data.telemetry.index[0].date(), data.telemetry.index[-1].date()
    period = c3.date_input(
        "Period", value=(last - pd.Timedelta(days=6), last), min_value=first, max_value=last,
        key=f"period_{data.year}",
    )
    if len(period) != 2:
        st.info("Choose the last day of the period.")
        return
    start, end = pd.Timestamp(period[0]), pd.Timestamp(period[1]) + pd.Timedelta(hours=23, minutes=55)
    series = data.get_sensor_series(sensor, start, end)
    unit, usual = meta.loc[sensor, "unit"], float(data.telemetry[sensor].median())

    cards = [
        ("Last reading", f"{series.iloc[-1]:.2f} {unit}", f"{series.index[-1]:%d %b %Y %H:%M}"),
        ("Compared with the year", f"{series.iloc[-1] - usual:+.2f} {unit}",
         f"{data.year} median: {usual:.2f} {unit}"),
        ("Range in this period", f"{series.min():.2f} to {series.max():.2f}", unit),
        ("Connected pipes", meta.loc[sensor, "linked_pipe"], "From the network model"),
    ]
    for column, card in zip(st.columns(4), cards):
        with column:
            render_kpi_card(*card)

    average = st.checkbox("Show the 1-hour average")
    st.plotly_chart(
        _lines(series.to_frame(), f"{TYPES[kind]} ({unit})", series.rolling(12).mean() if average else None),
        width="stretch",
    )
    st.download_button(
        "Download these readings (CSV)", series.to_csv().encode("utf-8"),
        f"aquaguard_{sensor}_{period[0]}_{period[1]}.csv", "text/csv",
    )

    st.subheader("Compare sensors of the same type")
    chosen = st.multiselect(
        "Up to four sensors", options, default=options[:3], max_selections=4,
        format_func=lambda s: meta.loc[s, "element_id"], key=f"compare_{kind}",
    )
    change = st.checkbox("Show the change from each sensor's median", value=kind == "pressure")
    if chosen:
        frame = data.telemetry.loc[start:end, chosen]
        if change:
            frame = frame - data.telemetry[chosen].median()
        st.plotly_chart(_lines(frame, f"{'Change' if change else TYPES[kind]} ({unit})"), width="stretch")
