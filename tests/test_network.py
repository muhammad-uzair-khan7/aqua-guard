import pandas as pd
import pytest

from services.evaluation import load_evaluation
from services.hydraulics import leak_patterns, rank_leak_locations, what_if
from services.network_service import leak_events, node_areas, pipe_table, sensor_table, topology
from services.pipeline import processed_path


def test_inventory_and_areas_come_from_the_model():
    parts = topology()
    assert (len(parts["junctions"]), len(parts["pipes"])) == (782, 905)
    counts = pd.Series(node_areas()).value_counts()
    assert counts["Area A"] == 657 and counts["Area C"] == 93 and counts["Area B"] == 31


def test_every_sensor_link_exists_in_the_model():
    sensors, pipes = sensor_table(), pipe_table()
    assert len(sensors) == 119 and sensors["sensor_id"].is_unique
    for row in sensors[sensors["sensor_type"] != "flow"].itertuples():
        for pipe in row.linked_pipe.split(", "):
            assert row.node_id in (pipes.loc[pipe, "start"], pipes.loc[pipe, "end"])


def test_leak_events_are_one_per_pipe():
    assert len(leak_events(2018)) == 14 and len(leak_events(2019)) == 23


def test_simulated_leak_is_strongest_at_its_own_sensor():
    patterns = leak_patterns()
    assert patterns.shape == (782, 33)
    assert patterns.loc["n288"].idxmax() == "pressure_n288"


def test_known_large_leak_is_found_nearby():
    telemetry = pd.read_parquet(processed_path(2019, "telemetry"))
    found = rank_leak_locations(telemetry, pd.Timestamp("2019-01-24 18:30"))  # p827, 26 m³/h
    assert found["ranking"]["pipe_id"].head(5).isin(["p827"]).any()
    assert 15 < found["leak_size_m3h"] < 40
    with pytest.raises(ValueError):
        rank_leak_locations(telemetry, pd.Timestamp("2019-01-02"))
    with pytest.raises(ValueError):
        rank_leak_locations(telemetry, telemetry.index[-1])


def test_large_leaks_in_2019_are_usually_within_300_m():
    rows = [r for r in load_evaluation()["location"] if r["year"] == 2019 and r["peak_m3h"] >= 15]
    near = [r for r in rows if r["distance_m"] is not None and r["distance_m"] <= 300]
    assert (len(near), len(rows)) == (5, 8)


def test_what_if_cases_behave_like_water():
    same = what_if()
    assert same["nodes"]["change_m"].abs().max() < 0.01
    leak = what_if(leak_pipe="p369", leak_m3h=30)
    assert leak["inflow_scenario"] - leak["inflow_normal"] == pytest.approx(30, abs=2)
    assert leak["nodes"]["change_m"].min() < -0.5
    assert what_if(closed_pipe="p239")["nodes"]["cut_off"].sum() == 92  # all of Area C
