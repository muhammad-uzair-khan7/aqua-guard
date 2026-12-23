import numpy as np

def probability_to_logit(probabilities):

    probabilities = np.clip(
        np.asarray(probabilities),
        1e-6,
        1 - 1e-6
    )

    return np.log(
        probabilities / (1 - probabilities)
    ).reshape(-1, 1)



def calibrate_probability(calibrator, probabilities):

    probabilities = np.asarray(probabilities)

    if not np.isfinite(probabilities).all():
        raise ValueError("Invalid input probabilities.")

    if not (
        (probabilities >= 0)
        & (probabilities <= 1)
    ).all():
        raise ValueError("Probability outside valid range.")

    log_odds = probability_to_logit(probabilities)

    positive_index = list(
        calibrator.classes_
    ).index(1)

    calibrated = calibrator.predict_proba(
        log_odds
    )[:, positive_index]

    calibrated = np.asarray(
        calibrated,
        dtype=float
    ).reshape(-1)

    if len(calibrated) != len(probabilities):
        raise ValueError("Calibration shape mismatch.")

    if not np.isfinite(calibrated).all():
        raise ValueError("Invalid calibrated probabilities.")

    if not (
        (calibrated >= 0)
        & (calibrated <= 1)
    ).all():
        raise ValueError("Invalid probability range.")

    return calibrated
