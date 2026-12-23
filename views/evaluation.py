from __future__ import annotations

import pandas as pd
import streamlit as st

from services.data_service import WaterNetworkDataService
from services.evaluation import load_evaluation, location_summary
from services.incident_service import IncidentService
from utils.ui_components import render_page_header


def render_evaluation(data: WaterNetworkDataService, incidents: IncidentService) -> None:
    render_page_header("Model results", "Each model checked against the real leaks in the benchmark.")
    results = load_evaluation()
    if results is None:
        st.warning("Run build_data.py to make these results.")
        return
    risk = results["risk"]["2019"]

    st.subheader("Leakage-risk classifier")
    st.markdown(
        f"On 2019, which the model never saw, it is right **{risk['accuracy']:.2%}** of the time. "
        f"Leakage was high in **{risk['share_positive']:.2%}** of those readings, so a rule that "
        f"always says \"high leakage\" would be right **{risk['always_yes_accuracy']:.2%}** of the time. "
        "Accuracy and F1 therefore make this model look better than it is. Balanced accuracy and "
        "ROC AUC are the fair measures here: 0.50 is a guess and 1.00 is perfect."
    )
    names = {
        "accuracy": "Accuracy", "f1": "F1 score", "precision": "Precision",
        "recall": "Recall (high-leakage readings found)",
        "specificity": "Specificity (other readings cleared)",
        "balanced_accuracy": "Balanced accuracy", "roc_auc": "ROC AUC",
    }
    guess = {"accuracy": risk["always_yes_accuracy"], "f1": risk["always_yes_f1"],
             "precision": risk["share_positive"], "recall": 1.0, "specificity": 0.0,
             "balanced_accuracy": 0.5, "roc_auc": 0.5}
    st.dataframe(
        pd.DataFrame({
            "Measure": names.values(),
            "Model, 2019": [f"{risk[k]:.3f}" for k in names],
            "Always \"high\", 2019": [f"{guess[k]:.3f}" for k in names],
        }),
        hide_index=True, width="stretch",
    )

    st.subheader("Leak size estimate")
    size = results["size"]["2019"]
    st.markdown(
        f"The size estimate is off by {size['mean_error_m3h']:.0f} m³/h on average in 2019, with "
        f"R² = {size['r2']:.2f}. Below zero means it does worse than always giving the average, so "
        "AquaGuard does not show these sizes in alerts. They still make up 30% of the risk score."
    )

    st.subheader("Anomaly detector")
    a18, a19 = results["anomaly"]["2018"], results["anomaly"]["2019"]
    st.markdown(
        f"It flagged {a18['flagged']} of {a18['readings']:,} readings in September to December 2018 and "
        f"{a19['flagged']:,} of {a19['readings']:,} in 2019. Total leakage was usually higher when it "
        f"flagged a reading (2019 median {a19['median_leak_when_flagged_m3h']:.0f} m³/h, against "
        f"{a19['median_leak_otherwise_m3h']:.0f} m³/h otherwise), but a flag does not prove a leak."
    )

    st.subheader("Leak location")
    st.markdown(
        "Distance along the pipes from the best match to the real leak. The method was chosen on 2018, "
        "so 2019 is the fair test. The leak's start time was given to it, which an operator would "
        "have to judge from an alert."
    )
    summary = location_summary(results["location"])
    summary["Median distance (m)"] = summary["Median distance (m)"].round(0)
    st.dataframe(summary, hide_index=True, width="stretch")
    with st.expander("Every leak"):
        table = pd.DataFrame(results["location"])
        table["distance_m"] = table["distance_m"].map(
            lambda v: "Different area" if pd.isna(v) else f"{v:.0f}")
        st.dataframe(
            table.rename(columns={
                "year": "Year", "pipe": "Leaking pipe", "area": "Area", "peak_m3h": "Peak size (m³/h)",
                "distance_m": "Distance (m)", "true_pipe_rank": "Rank of the true pipe"}),
            hide_index=True, width="stretch",
        )
