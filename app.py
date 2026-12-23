from __future__ import annotations

import subprocess
import sys

import streamlit as st

from services.incident_service import IncidentService
from services.pipeline import is_built, raw_files
from utils.constants import APP_NAME, NETWORK_FILE, PROJECT_ROOT, YEARS
from utils.ui_components import inject_custom_css

st.set_page_config(page_title=f"{APP_NAME} water network", page_icon="💧", layout="wide")
inject_custom_css()


@st.cache_resource(
    show_spinner="First start: scoring two years of readings. This takes about a minute."
)
def build_once() -> None:
    """A separate program, and only one, however many browser tabs are open."""
    subprocess.run([sys.executable, str(PROJECT_ROOT / "build_data.py")], cwd=PROJECT_ROOT, check=True)


def prepare_data() -> None:
    """Scores the raw files the first time the application starts."""
    from services.evaluation import PATH as evaluation_file

    if all(is_built(year) for year in YEARS) and evaluation_file.is_file():
        return
    missing = [p for year in YEARS for p in raw_files(year) if not p.is_file()]
    if not NETWORK_FILE.is_file():
        missing.append(NETWORK_FILE)
    if missing:
        st.error("These data files are missing from data/raw: " + ", ".join(p.name for p in missing))
        st.stop()
    build_once()


prepare_data()


@st.cache_resource(show_spinner="Loading readings", max_entries=2)
def get_data(year: int):
    from services.data_service import WaterNetworkDataService

    return WaterNetworkDataService(year)


@st.cache_resource
def get_incidents() -> IncidentService:
    return IncidentService()


def page(render, title: str, icon: str, path: str, default: bool = False):
    return st.Page(
        lambda: render(get_data(st.session_state["year"]), get_incidents()),
        title=title, icon=icon, url_path=path, default=default,
    )


from views.alerts import render_alerts  # noqa: E402
from views.cases import render_cases  # noqa: E402
from views.dashboard import render_dashboard  # noqa: E402
from views.evaluation import render_evaluation  # noqa: E402
from views.incidents import render_incident_management  # noqa: E402
from views.monitor import render_monitor  # noqa: E402
from views.network import render_network  # noqa: E402
from views.system import render_system  # noqa: E402
from views.telemetry import render_telemetry_explorer  # noqa: E402

navigation = st.navigation(
    {
        "Operations": [
            page(render_dashboard, "Dashboard", ":material/dashboard:", "dashboard", True),
            page(render_monitor, "Monitor", ":material/play_circle:", "monitor"),
            page(render_incident_management, "Incidents", ":material/assignment:", "incidents"),
            page(render_cases, "Case tracking", ":material/badge:", "cases"),
            page(render_alerts, "Alert messages", ":material/notifications:", "alerts"),
        ],
        "Analysis": [
            page(render_telemetry_explorer, "Sensor readings", ":material/show_chart:", "readings"),
            page(render_network, "Network and leaks", ":material/hub:", "network"),
            page(render_evaluation, "Model results", ":material/fact_check:", "models"),
        ],
        "Setup": [page(render_system, "System", ":material/settings:", "system")],
    }
)

with st.sidebar:
    st.selectbox("Benchmark year", YEARS, key="year")
    summary = get_incidents().get_summary()
    st.caption(f"{summary['open']} open incidents of {summary['total']}")

navigation.run()
