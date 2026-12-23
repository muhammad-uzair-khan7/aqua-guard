
import numpy as np
import pandas as pd


def calculate_risk(predictions, config):

    result = predictions.copy()

    cls_weight = config["classification_weight"]
    reg_weight = config["regression_weight"]

    if not np.isclose(cls_weight + reg_weight, 1):
        raise ValueError("Risk weights must sum to one.")

    reference = config[
        "magnitude_normalization_reference"
    ]

    if reference <= 0:
        raise ValueError("Invalid magnitude reference.")

    result["Normalized_Magnitude"] = (
        result["Predicted_Leakage_Magnitude"]
        / reference
    ).clip(0, 1)

    result["Classification_Contribution"] = (
        100 * cls_weight
        * result["Elevated_Leakage_Probability"]
    )

    result["Regression_Contribution"] = (
        100 * reg_weight
        * result["Normalized_Magnitude"]
    )

    result["Risk_Score"] = (
        result["Classification_Contribution"]
        + result["Regression_Contribution"]
    ).clip(0, 100)

    result["Risk_Level"] = pd.cut(
        result["Risk_Score"],
        bins=[0, 25, 50, 75, np.inf],
        labels=config["risk_level_names"],
        right=False,
        include_lowest=True
    ).astype(str)

    result["Alert_Flag"] = (
        result["Risk_Level"].isin(["High", "Critical"])
        | result["Elevated_Leakage_Flag"].eq(1)
    ).astype("int8")

    return result
