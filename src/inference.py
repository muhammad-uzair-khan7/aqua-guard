from xgboost import XGBClassifier

from pathlib import Path
import json
import joblib
import numpy as np
import pandas as pd

from feature_engineering import build_features
from calibration import calibrate_probability


class AquaGuardEngine:

    def __init__(self, deployment_root=None):

        self.root = (
            Path(deployment_root)
            if deployment_root is not None
            else Path(__file__).resolve().parents[1]
        )

        with open(
            self.root / "config"
            / "Deployment_Manifest.json"
        ) as file:
            self.manifest = json.load(file)

        self.config = self.manifest["risk_configuration"]

        self.classifier = XGBClassifier()
        self.classifier.load_model(
            str(self.root / "models" / "Optimized_Classifier.ubj")
        )

        self.regressor = joblib.load(
            self.root / "models"
            / "Optimized_Regressor.joblib"
        )

        self.calibrator = joblib.load(
            self.root / "models"
            / "Probability_Calibrator.joblib"
        )

        self.cls_features = (
            self.manifest["classifier"]["features"]
        )

        self.reg_features = (
            self.manifest["regressor"]["features"]
        )

    def predict_features(self, features):

        X_cls = features[
            self.cls_features
        ].astype("float32")

        X_reg = features[
            self.reg_features
        ].astype("float32")

        positive_index = list(
            self.classifier.classes_
        ).index(1)

        raw_probability = self.classifier.predict_proba(
            X_cls
        )[:, positive_index]

        calibrated_probability = calibrate_probability(
            self.calibrator,
            raw_probability
        )

        magnitude = self.regressor.predict(X_reg)

        if not np.isfinite(magnitude).all():
            raise ValueError("Invalid magnitude prediction.")

        magnitude = np.maximum(magnitude, 0)

        return pd.DataFrame({
            "Timestamp": features["Timestamp"].to_numpy(),
            "Raw_Probability": raw_probability,
            "Elevated_Leakage_Probability":
                calibrated_probability,
            "Predicted_Leakage_Magnitude": magnitude,
            "Elevated_Leakage_Flag": (
                calibrated_probability
                >= self.config["classification_threshold"]
            ).astype("int8")
        })

    def predict(self, sensor_frame):

        features = build_features(sensor_frame)

        return self.predict_features(features)
