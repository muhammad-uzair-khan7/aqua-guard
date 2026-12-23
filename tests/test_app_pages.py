"""Opens every page of the real application and checks that none fails."""
import pytest
from streamlit.testing.v1 import AppTest

PAGES = ["cases", "dashboard", "monitor", "incidents", "alerts", "readings", "network", "models", "system"]


@pytest.mark.parametrize("page", PAGES)
def test_page_opens(page):
    import views.alerts, views.cases, views.dashboard, views.evaluation, views.incidents
    import views.monitor, views.network, views.system, views.telemetry

    render = {
        "cases": "views.cases:render_cases",
        "dashboard": "views.dashboard:render_dashboard", "monitor": "views.monitor:render_monitor",
        "incidents": "views.incidents:render_incident_management", "alerts": "views.alerts:render_alerts",
        "readings": "views.telemetry:render_telemetry_explorer", "network": "views.network:render_network",
        "models": "views.evaluation:render_evaluation", "system": "views.system:render_system",
    }[page]
    module, name = render.split(":")
    app = AppTest.from_string(
        f"""
import streamlit as st
from {module} import {name}
from services.data_service import WaterNetworkDataService
from services.incident_service import IncidentService
get = st.cache_resource(lambda: WaterNetworkDataService(2018))
{name}(get(), IncidentService())
""",
        default_timeout=60,
    ).run()
    assert not app.exception, app.exception
    assert app.title[0].value
