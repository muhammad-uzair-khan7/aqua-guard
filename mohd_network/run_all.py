from pathlib import Path
import sys
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import f1_score, precision_score, recall_score

CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

import config
from build_features import build_year_feature_matrix, create_binary_labels
from parse_network_and_leaks import build_clean_leaks, parse_ltown_topology


def main() -> None:
    dataset_dir = Path(config.DATASET_DIR)
    out_dir = Path(config.OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[1/4] Parsing L-TOWN topology from: {dataset_dir / config.NETWORK_FILE}")
    topo = parse_ltown_topology(dataset_dir / config.NETWORK_FILE)
    sensor_rows = [
        {"sensor_type": s_type, "element_id": sid}
        for s_type, s_list in topo["sensors"].items()
        for sid in s_list
    ]
    pd.DataFrame(sensor_rows).to_csv(out_dir / "sensors_ltown.csv", index=False)

    print("[2/4] Unifying 2018 & 2019 leakage ground truth...")
    leaks_df = build_clean_leaks(
        dataset_dir=dataset_dir,
        leaks_2018=config.LEAK_FILE_2018,
        leaks_2019=config.LEAK_FILE_2019,
    )
    leaks_df.to_csv(out_dir / "leak_events_unified.csv", index=False)

    print("[3/4] Building 2018 and 2019 hourly feature matrices...")
    X_2018 = build_year_feature_matrix(dataset_dir, config.FILES_2018)
    X_2019 = build_year_feature_matrix(dataset_dir, config.FILES_2019)

    X_2018.to_parquet(out_dir / "features_2018.parquet") if _has_pyarrow() else X_2018.to_csv(out_dir / "features_2018.csv")
    X_2019.to_parquet(out_dir / "features_2019.parquet") if _has_pyarrow() else X_2019.to_csv(out_dir / "features_2019.csv")

    y_2018 = create_binary_labels(X_2018.index, leaks_df[leaks_df["year"] == 2018])
    y_2019 = create_binary_labels(X_2019.index, leaks_df[leaks_df["year"] == 2019])

    print("[4/4] Training 2018 baseline detector and predicting 2019...")
    common_cols = [c for c in X_2018.columns if c in X_2019.columns]
    if not common_cols:
        raise RuntimeError("No overlapping feature columns between 2018 and 2019.")

    contamination = float(np.clip(y_2018.mean(), 0.02, 0.25)) if y_2018.sum() > 0 else 0.05
    clf = IsolationForest(
        n_estimators=200,
        contamination=contamination,
        random_state=42,
        n_jobs=-1,
    )
    clf.fit(X_2018[common_cols])

    scores_2019 = -clf.decision_function(X_2019[common_cols])
    preds_2019 = (clf.predict(X_2019[common_cols]) == -1).astype(int)

    pred_df = pd.DataFrame(
        {
            "timestamp": X_2019.index,
            "anomaly_score": scores_2019,
            "predicted_leak": preds_2019,
            "true_leak": y_2019.values,
        }
    )
    pred_df.to_csv(out_dir / "predictions_2019.csv", index=False)

    summary_lines = [
        "MOHD_NETWORK PIPELINE RUN SUMMARY",
        "================================",
        f"Dataset folder : {dataset_dir.resolve()}",
        f"Output folder  : {out_dir.resolve()}",
        f"Junctions={len(topo['junctions'])}, Pipes={len(topo['pipes'])}, "
        f"Reservoirs={len(topo['reservoirs'])}, Tanks={len(topo['tanks'])}, "
        f"Pumps={len(topo['pumps'])}, Valves={len(topo['valves'])}",
        f"Unified leak rows : {len(leaks_df)}",
        f"2018 hourly rows  : {len(X_2018)} | 2019 hourly rows : {len(X_2019)}",
        f"Flagged 2019 hours: {int(preds_2019.sum())} / {len(preds_2019)}",
    ]

    if y_2019.sum() > 0:
        p = precision_score(y_2019, preds_2019, zero_division=0)
        r = recall_score(y_2019, preds_2019, zero_division=0)
        f1 = f1_score(y_2019, preds_2019, zero_division=0)
        summary_lines.append(
            f"Share of 2019 hours with a real leak: {y_2019.mean():.4f} "
            "(at 1.0, precision is always 1.0 and says nothing about the detector)"
        )
        summary_lines.append(f"2019 Metrics      -> Precision={p:.4f}, Recall={r:.4f}, F1={f1:.4f}")

    summary_txt = "\n".join(summary_lines) + "\n"
    (out_dir / "run_summary.txt").write_text(summary_txt, encoding="utf-8")
    print("\n" + summary_txt)


def _has_pyarrow() -> bool:
    try:
        import pyarrow  # noqa: F401
        return True
    except ImportError:
        return False


if __name__ == "__main__":
    main()