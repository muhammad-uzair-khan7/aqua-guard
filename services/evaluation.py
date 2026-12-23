"""Checks each model against the benchmark's real leaks, and says what a guess would score."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from services.hydraulics import RELIABLE_LEAK_M3H, rank_leak_locations
from services.network_service import leak_events, pipe_distance_m
from services.pipeline import processed_path, risk_pipeline
from utils.constants import ANOMALY_TEST_START, PROCESSED_DIR, YEARS

PATH = PROCESSED_DIR / "evaluation.json"


def classification_scores(truth: np.ndarray, predicted: np.ndarray, score: np.ndarray) -> dict:
    truth, predicted = truth.astype(bool), predicted.astype(bool)
    hit, false_alarm = int((truth & predicted).sum()), int((~truth & predicted).sum())
    missed, quiet = int((truth & ~predicted).sum()), int((~truth & ~predicted).sum())
    share = float(truth.mean())
    recall, specificity = hit / (hit + missed), quiet / (quiet + false_alarm)
    return {
        "readings": len(truth),
        "share_positive": share,
        "accuracy": float((truth == predicted).mean()),
        "precision": hit / (hit + false_alarm),
        "recall": recall,
        "specificity": specificity,
        "f1": 2 * hit / (2 * hit + false_alarm + missed),
        "balanced_accuracy": (recall + specificity) / 2,
        "roc_auc": float(roc_auc_score(truth, score)),
        "always_yes_accuracy": share,
        "always_yes_f1": 2 * share / (1 + share),
    }


def evaluate() -> dict:
    result: dict = {"risk": {}, "size": {}, "anomaly": {}, "location": []}
    threshold = risk_pipeline().engine.config["elevated_magnitude_threshold"]
    for year in YEARS:
        scores = pd.read_parquet(processed_path(year, "scores"))
        leak = pd.read_parquet(processed_path(year, "leaks")).sum(axis=1).reindex(scores.index)
        result["risk"][str(year)] = classification_scores(
            (leak >= threshold).to_numpy(),
            scores["Elevated_Leakage_Flag"].to_numpy(),
            scores["Raw_Probability"].to_numpy(),
        )
        error = scores["Predicted_Leakage_Magnitude"] - leak
        result["size"][str(year)] = {
            "mean_error_m3h": float(error.abs().mean()),
            "r2": float(1 - (error**2).sum() / ((leak - leak.mean()) ** 2).sum()),
        }
        tested = scores[scores.index >= ANOMALY_TEST_START]
        flagged = tested["is_anomaly"]
        result["anomaly"][str(year)] = {
            "readings": len(tested),
            "flagged": int(flagged.sum()),
            "median_leak_when_flagged_m3h": float(leak[tested.index][flagged].median()),
            "median_leak_otherwise_m3h": float(leak[tested.index][~flagged].median()),
        }

        telemetry = pd.read_parquet(processed_path(year, "telemetry"))
        for event in leak_events(year).itertuples():
            try:
                found = rank_leak_locations(telemetry, event.start_time, event.half_size_time)
            except ValueError:
                continue  # the leak began before there was a week of history
            ranking = found["ranking"].set_index("pipe_id")["rank"]
            result["location"].append(
                {
                    "year": year,
                    "pipe": event.location_id,
                    "area": event.area,
                    "peak_m3h": round(event.flow_value, 1),
                    "distance_m": pipe_distance_m(found["best_node"], event.location_id),
                    "true_pipe_rank": int(ranking[event.location_id]),
                }
            )
    PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def load_evaluation() -> dict | None:
    return json.loads(PATH.read_text(encoding="utf-8")) if PATH.is_file() else None


def location_summary(rows: list[dict]) -> pd.DataFrame:
    """Location accuracy by year and leak size. No path along pipes counts as a miss."""
    table = pd.DataFrame(rows)
    table["within_300"] = table["distance_m"].fillna(np.inf) <= 300
    table["distance_m"] = table["distance_m"].fillna(np.inf)
    large = table["peak_m3h"] >= RELIABLE_LEAK_M3H
    table["Leak size"] = np.where(
        large, f"{RELIABLE_LEAK_M3H:.0f} m³/h or more", f"Under {RELIABLE_LEAK_M3H:.0f} m³/h"
    )
    return (
        table.groupby(["year", "Leak size"])
        .agg(
            Leaks=("pipe", "size"),
            within=("within_300", "sum"),
            median=("distance_m", "median"),
            rank=("true_pipe_rank", "median"),
        )
        .reset_index()
        .rename(
            columns={
                "year": "Year",
                "within": "Found within 300 m",
                "median": "Median distance (m)",
                "rank": "Median rank of the true pipe",
            }
        )
    )
