from pathlib import Path
import re
import numpy as np
import pandas as pd
from parse_network_and_leaks import read_tabular


def _detect_time_col(df: pd.DataFrame) -> str:
    for kw in ("timestamp", "datetime", "date_time", "time", "date"):
        for col in df.columns:
            if kw in col.lower():
                return col

    for col in df.columns[:3]:
        if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
            sample = df[col].dropna().astype(str).head(30)
            if not sample.empty and pd.to_datetime(sample, errors="coerce").notna().mean() >= 0.7:
                return col

    raise ValueError(f"Could not find a timestamp column in columns: {list(df.columns[:8])}")


def _parse_numeric_series(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")

    cleaned = (
        series.astype(str)
        .str.strip()
        .str.replace(r"\s+", "", regex=True)
        .str.replace(",", ".", regex=False)
    )
    direct = pd.to_numeric(cleaned, errors="coerce")
    if direct.notna().sum() > 0:
        return direct

    stripped = cleaned.str.replace(r"[^0-9.\-+eE]", "", regex=True)
    return pd.to_numeric(stripped, errors="coerce")


def _signal_hourly_summary(filepath: Path, signal_name: str) -> pd.DataFrame | None:
    df = read_tabular(filepath)
    tcol = _detect_time_col(df)

    ts = pd.to_datetime(df[tcol], errors="coerce")
    df = df.loc[ts.notna()].copy()
    df["_ts"] = ts.loc[ts.notna()]
    df = df.sort_values("_ts").drop_duplicates(subset=["_ts"], keep="last").set_index("_ts")

    num_cols = {}
    for col in df.columns:
        if col == tcol:
            continue
        s = _parse_numeric_series(df[col])
        if s.notna().sum() > 0:
            num_cols[col] = s

    if not num_cols:
        print(f"[WARN] No numeric signal columns found in {filepath.name}; skipping '{signal_name}'.")
        return None

    num_df = pd.DataFrame(num_cols, index=df.index).replace([np.inf, -np.inf], np.nan)
    hourly = num_df.resample("1h").mean()

    summary = pd.DataFrame(index=hourly.index)
    summary[f"{signal_name}_mean"] = hourly.mean(axis=1)
    summary[f"{signal_name}_std"] = hourly.std(axis=1).fillna(0.0)
    summary[f"{signal_name}_min"] = hourly.min(axis=1)
    summary[f"{signal_name}_max"] = hourly.max(axis=1)
    return summary


def build_year_feature_matrix(dataset_dir: Path, file_map: dict[str, str]) -> pd.DataFrame:
    parts = []
    for sig_name, fname in file_map.items():
        sig_df = _signal_hourly_summary(dataset_dir / fname, sig_name)
        if sig_df is not None and not sig_df.empty:
            parts.append(sig_df)

    if not parts:
        raise ValueError(f"No usable telemetry signals found in {dataset_dir}")

    combined = pd.concat(parts, axis=1).sort_index()
    combined = combined[~combined.index.duplicated(keep="last")]
    combined = combined.interpolate(method="time", limit=12).ffill().bfill()

    feat = pd.DataFrame(index=combined.index)
    mean_cols = [c for c in combined.columns if c.endswith("_mean")]
    feat["global_mean"] = combined[mean_cols].mean(axis=1)
    feat["global_std"] = combined[mean_cols].std(axis=1).fillna(0.0)

    p_col = "pressure_mean" if "pressure_mean" in combined.columns else None
    f_col = "flows_mean" if "flows_mean" in combined.columns else None
    d_col = "demands_mean" if "demands_mean" in combined.columns else None
    l_col = "levels_mean" if "levels_mean" in combined.columns else None

    if p_col:
        feat["pressure_mean"] = combined[p_col]
        feat["pressure_drop_1h"] = -combined[p_col].diff(1).fillna(0.0)
        feat["pressure_drop_6h"] = -combined[p_col].diff(6).fillna(0.0)
    if f_col and d_col:
        feat["flow_minus_demand"] = combined[f_col] - combined[d_col]
    elif f_col:
        feat["flows_mean"] = combined[f_col]
    if l_col:
        feat["levels_mean"] = combined[l_col]
        feat["level_delta_1h"] = combined[l_col].diff(1).fillna(0.0)

    anchor = feat["pressure_mean"] if "pressure_mean" in feat.columns else feat["global_mean"]
    roll_mean = anchor.rolling(24, min_periods=1).mean()
    roll_std = anchor.rolling(24, min_periods=1).std().replace(0, np.nan).fillna(1.0)

    feat["zscore_24h"] = (anchor - roll_mean) / (roll_std + 1e-6)
    feat["abs_delta_3h"] = anchor.diff(3).abs().fillna(0.0)
    feat["hour"] = feat.index.hour.astype(float)
    feat["dayofweek"] = feat.index.dayofweek.astype(float)

    return feat.replace([np.inf, -np.inf], np.nan).fillna(0.0)


def create_binary_labels(index: pd.DatetimeIndex, leaks_df: pd.DataFrame) -> pd.Series:
    y = pd.Series(0, index=index, dtype=int)
    if index.empty or leaks_df.empty:
        return y
    for _, r in leaks_df.dropna(subset=["start_time", "end_time"]).iterrows():
        y.loc[(index >= r["start_time"]) & (index <= r["end_time"])] = 1
    return y