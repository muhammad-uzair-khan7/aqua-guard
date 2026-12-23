"""The trained models still give the results the team reported."""
import numpy as np
import pandas as pd
import pytest

from services.evaluation import classification_scores, load_evaluation
from services.pipeline import (
    anomaly_column_map, load_raw_telemetry, processed_path, score_anomalies, score_risk, to_risk_input,
)


@pytest.fixture(scope="module")
def telemetry():
    return pd.read_parquet(processed_path(2018, "telemetry"))


@pytest.fixture(scope="module")
def scores():
    return pd.read_parquet(processed_path(2018, "scores"))


def test_raw_files_have_119_channels_and_a_full_year():
    raw = load_raw_telemetry(2018)
    assert raw.shape == (105_120, 119)
    assert (raw.index.to_series().diff().dropna() == pd.Timedelta(minutes=5)).all()


def test_adapters_use_the_right_sensor(telemetry):
    mapping = anomaly_column_map()
    assert len(mapping) == 119
    # n31 has a pressure sensor and a customer meter, so it is the easy one to swap.
    assert mapping["n31_x"] == "pressure_n31" and mapping["n31_y"] == "demand_n31"
    assert mapping["n54"] == "pressure_n54" and mapping["n2"] == "demand_n2"
    risk = to_risk_input(telemetry.head(20))
    assert risk.shape == (20, 38)
    assert (risk["pressures_n54"].to_numpy() == telemetry["pressure_n54"].head(20).to_numpy()).all()


def test_anomaly_detector_reproduces_the_16_reported_readings(scores):
    assert scores.loc["2018-09-01":, "is_anomaly"].sum() == 16


def test_risk_classifier_reproduces_the_reported_2019_scores():
    risk = load_evaluation()["risk"]["2019"]
    assert risk["accuracy"] == pytest.approx(0.8375, abs=1e-4)
    assert risk["precision"] == pytest.approx(0.9156, abs=1e-4)
    assert risk["recall"] == pytest.approx(0.8927, abs=1e-4)


def test_classification_scores_on_a_small_known_case():
    result = classification_scores(
        np.array([1, 1, 1, 0]), np.array([1, 1, 0, 1]), np.array([0.9, 0.8, 0.2, 0.6])
    )
    assert result["accuracy"] == 0.5 and result["always_yes_accuracy"] == 0.75
    assert result["precision"] == pytest.approx(2 / 3) and result["specificity"] == 0


def test_scoring_one_reading_matches_scoring_the_year(telemetry, scores):
    where = np.random.default_rng(1).integers(20, len(telemetry), 40)
    gaps = []
    for i in where:
        window = telemetry.iloc[i - 12 : i + 1]
        now = window.index[-1]
        assert score_anomalies(window)["anomaly_score"].iloc[-1] == pytest.approx(
            scores.loc[now, "anomaly_score"], abs=1e-9)
        gaps.append(abs(score_risk(window)["Risk_Score"].iloc[-1] - scores.loc[now, "Risk_Score"]))
    # Rounding inside pandas' rolling standard deviation can move a tree split.
    assert np.median(gaps) < 0.5 and max(gaps) < 15
