import pandas as pd
import pytest

from services.incident_service import IncidentService
from services.monitor_service import Monitor, read_new_rows
from services.notification_service import AlertSettings, NotificationService
from services.pipeline import processed_path


@pytest.fixture(scope="module")
def period():
    telemetry = pd.read_parquet(processed_path(2018, "telemetry"))
    return telemetry.loc["2018-10-26 23:25":"2018-10-27 01:10"]


def replay(monitor, rows):
    return [monitor.process(t, v) for t, v in rows.iterrows()]


def test_anomaly_raises_one_alert_message_and_incident(period):
    incidents = IncidentService()
    notifier = NotificationService(incidents.db, AlertSettings())
    readings = replay(Monitor("Replay", "run1", notifier, incidents), period)

    flagged = [r.timestamp for r in readings if r.is_anomaly]
    assert flagged[0] == pd.Timestamp("2018-10-27 00:30") and len(flagged) > 1
    events = [e for r in readings for e in r.events if e.kind == "anomaly"]
    # The alert comes with the first flagged reading, and later ones do not repeat it.
    assert events[0].detected_at == flagged[0]
    assert len([e for e in events if "critical" not in e.title]) == 1

    every = [e for r in readings for e in r.events]
    log = incidents.db.get_notifications()
    assert len(log) == len(every) and {n["status"] for n in log} == {"test"}
    assert {n["channel"] for n in log} == {"email"}
    items = incidents.list_incidents()
    assert len(items) == len(every) and all(i["pipe_id"] == "Not located" for i in items)


def test_bad_repeated_and_missing_readings_are_reported(period):
    monitor = Monitor("Replay", "run2")
    first, second, later = period.index[0], period.index[1], period.index[5]
    monitor.process(first, period.iloc[0])
    assert "ignored" in monitor.process(first, period.iloc[0]).problem
    assert "Gap" in monitor.process(later, period.iloc[5]).problem
    broken = period.iloc[6].copy()
    broken["pressure_n54"] = float("nan")
    assert "pressure_n54" in monitor.process(period.index[6], broken).problem
    assert monitor.buffer.empty
    assert second not in monitor.buffer.index


def test_live_file_waits_for_a_complete_row(tmp_path, period):
    path = tmp_path / "readings.csv"
    assert read_new_rows(path, None).empty
    text = period.head(3).to_csv()
    path.write_text(text + "2018-10-26 23:40:00,1.0,2", encoding="utf-8")
    rows = read_new_rows(path, None)
    assert len(rows) == 3 and rows.shape[1] == 119
    assert len(read_new_rows(path, period.index[1])) == 1


def test_larger_leak_raises_its_own_alert_while_risk_is_already_high():
    from services.monitor_service import Reading

    monitor = Monitor("Replay", "run3", quiet_hours=24)
    risk = pd.Series({"Elevated_Leakage_Probability": 0.9})
    levels = ["High"] * 40 + ["Critical"] * 3
    times = pd.date_range("2018-01-01", periods=len(levels), freq="h")
    events = [
        monitor._event("risk", Reading(t, risk_score=80, risk_level=level), risk)
        for t, level in zip(times, levels)
    ]
    assert [i for i, e in enumerate(events) if e] == [0, 40]
    assert "critical" in events[40].title


def test_unreadable_dates_are_reported_instead_of_waiting_forever(tmp_path):
    path = tmp_path / "readings.csv"
    path.write_text("Timestamp,a\nsoon,1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="date and time"):
        read_new_rows(path, None)


PAGE = """
import streamlit as st
from views.monitor import render_monitor
from services.data_service import WaterNetworkDataService
from services.incident_service import IncidentService
get = st.cache_resource(lambda: WaterNetworkDataService(2018))
render_monitor(get(), IncidentService())
"""


def watch_live_file(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    import views.monitor as page

    folder = tmp_path / "data" / "live"
    monkeypatch.setattr(page, "LIVE_FILE", folder / "readings.csv")
    monkeypatch.setattr(page, "SAMPLE_FEED_FILE", folder / "sample_readings.csv")
    app = AppTest.from_string(PAGE, default_timeout=60).run()
    app.radio[0].set_value(page.LIVE).run()
    return app, page


def press(app, label):
    next(b for b in app.button if b.label == label).click().run()


def test_live_page_works_with_no_sensor_program(tmp_path, monkeypatch):
    app, page = watch_live_file(tmp_path, monkeypatch)
    press(app, "Start")
    for _ in range(70):
        if not app.session_state["monitor"]["running"]:
            break
        app.run()
    run = app.session_state["monitor"]
    assert not app.exception and not run["error"] and not run["running"]
    assert len(run["readings"]) == len(run["rows"]) == 157
    assert any(r.is_anomaly for r in run["readings"])
    assert page.SAMPLE_FEED_FILE.is_file() and not page.LIVE_FILE.exists()
    sources = {i["source"] for i in IncidentService().list_incidents()}
    assert sources == {"Sample live feed (historical data)"}


def test_live_page_says_what_it_waits_for_and_then_starts(tmp_path, monkeypatch, period):
    app, page = watch_live_file(tmp_path, monkeypatch)
    app.radio[1].set_value(page.OWN).run()
    press(app, "Start")
    assert any("does not exist yet" in w.value for w in app.warning)
    page.LIVE_FILE.parent.mkdir(parents=True)
    period.head(3).to_csv(page.LIVE_FILE)
    app.run()
    assert len(app.session_state["monitor"]["readings"]) == 3
