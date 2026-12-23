"""Shared page pieces. Text from the database is escaped before it reaches HTML."""
from __future__ import annotations

from html import escape

import plotly.graph_objects as go
import streamlit as st

from utils.constants import RISK_COLORS

INK, MUTED, GRID, SURFACE = "#E6F1FF", "#9FB3CC", "#1E3A5F", "#112240"


def inject_custom_css() -> None:
    st.markdown(
        f"""
        <style>
        .block-container {{ padding-top: 2.6rem; }}
        .ag-kpi, .ag-card {{ background:{SURFACE}; border:1px solid {GRID}; border-radius:10px; }}
        .ag-kpi {{ padding:14px 16px; min-height:118px; }}
        .ag-kpi .t {{ color:{MUTED}; font-size:.84rem; }}
        .ag-kpi .v {{ color:{INK}; font-size:1.55rem; font-weight:650; margin:4px 0; }}
        .ag-kpi .s {{ color:{MUTED}; font-size:.8rem; }}
        .ag-card {{ padding:12px 14px; margin-bottom:8px; overflow-wrap:anywhere; }}
        .ag-card .m {{ color:{MUTED}; font-size:.84rem; }}
        .ag-badge {{ padding:2px 10px; border-radius:999px; font-size:.78rem; font-weight:600;
                     color:{INK}; white-space:nowrap; }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str) -> None:
    st.title(title)
    st.caption(subtitle)


def render_data_banner(text: str) -> None:
    st.info(text, icon="🗂️")


def render_kpi_card(title: str, value: str, note: str = "") -> None:
    st.markdown(
        f'<div class="ag-kpi"><div class="t">{escape(title)}</div>'
        f'<div class="v">{escape(value)}</div><div class="s">{escape(note)}</div></div>',
        unsafe_allow_html=True,
    )


def severity_badge_html(severity: str) -> str:
    color = RISK_COLORS.get(severity, RISK_COLORS["Unknown"])
    return (
        f'<span class="ag-badge" style="background:{color}33; border:1px solid {color};">'
        f'<span style="color:{color};">●</span> {escape(severity)}</span>'
    )


def render_card(title: str, body: str, meta: str = "", severity: str | None = None) -> None:
    badge = severity_badge_html(severity) if severity else ""
    st.markdown(
        f'<div class="ag-card"><div style="display:flex;justify-content:space-between;gap:10px;">'
        f"<strong>{escape(title)}</strong>{badge}</div>"
        f'<div class="m">{escape(meta)}</div><div>{escape(body)}</div></div>',
        unsafe_allow_html=True,
    )


def style_figure(fig: go.Figure, height: int = 360, legend: bool = True) -> go.Figure:
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=SURFACE,
        font=dict(color=INK, size=13),
        height=height,
        margin=dict(l=10, r=10, t=36, b=10),
        showlegend=legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0),
    )
    fig.update_xaxes(gridcolor=GRID, zeroline=False)
    fig.update_yaxes(gridcolor=GRID, zeroline=False)
    return fig
