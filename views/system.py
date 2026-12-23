from __future__ import annotations

import sys
from importlib.metadata import version

import pandas as pd
import streamlit as st

from services.data_service import WaterNetworkDataService
from services.incident_service import IncidentService
from services.pipeline import raw_files
from utils.constants import APP_VERSION, NETWORK_FILE, PROJECT_ROOT, YEARS
from utils.ui_components import render_page_header

PARTS = [
    ("Anomaly detector", "ML/", "Muhammad Uzair"),
    ("Leakage-risk models and scoring", "src/, models/, config/", "Syed Umar Khalid"),
    ("Dashboard and incident records", "views/, database/", "Shafique Ahmed"),
    ("Network model reader", "mohd_network/", "Mohammed"),
    ("Adapters, alerts, monitor, leak location, what-if", "services/", "Integration"),
]


def render_system(data: WaterNetworkDataService, incidents: IncidentService) -> None:
    render_page_header("System", f"AquaGuard {APP_VERSION}: parts, files and versions.")

    st.subheader("How the parts fit together")
    st.dataframe(pd.DataFrame(PARTS, columns=["Part", "Folder", "From"]), hide_index=True, width="stretch")

    st.subheader("Data and model files")
    models = [PROJECT_ROOT / "ML" / f for f in ("isolation_forest.pkl", "scaler.pkl")] + [
        PROJECT_ROOT / "models" / f for f in
        ("Optimized_Classifier.ubj", "Optimized_Regressor.joblib", "Probability_Calibrator.joblib")
    ]
    files = [NETWORK_FILE, *(p for y in YEARS for p in raw_files(y)), *models]
    st.dataframe(
        pd.DataFrame(
            [{"File": p.relative_to(PROJECT_ROOT).as_posix(),
              "Status": "Found" if p.is_file() else "Missing",
              "Size (MB)": round(p.stat().st_size / 1e6, 2) if p.is_file() else None} for p in files]
        ),
        hide_index=True, width="stretch",
    )

    st.subheader("Versions")
    packages = ["streamlit", "pandas", "numpy", "scikit-learn", "xgboost", "wntr", "networkx"]
    rows = [("Python", sys.version.split()[0])] + [(p, version(p)) for p in packages]
    st.dataframe(pd.DataFrame(rows, columns=["Package", "Version"]), hide_index=True, width="stretch")
