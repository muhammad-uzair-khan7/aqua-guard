from pathlib import Path
import re
import numpy as np
import pandas as pd


def clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    cols = []
    seen = {}
    for raw in df.columns:
        name = re.sub(r"\s+", "_", str(raw).strip()).strip("_") or "unnamed"
        idx = seen.get(name, 0)
        seen[name] = idx + 1
        cols.append(name if idx == 0 else f"{name}_{idx}")
    df.columns = cols
    return df


def read_tabular(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Missing required file: {path}")

    ext = path.suffix.lower()
    if ext == ".csv":
        with open(path, encoding="utf-8", errors="ignore") as handle:
            header = handle.readline()
        # The original benchmark files use ";" between columns and "," for decimals.
        style = {"sep": ";", "decimal": ","} if ";" in header else {}
        try:
            df = pd.read_csv(path, low_memory=False, **style)
        except UnicodeDecodeError:
            df = pd.read_csv(path, encoding="latin-1", low_memory=False, **style)
    elif ext in {".xlsx", ".xls"}:
        df = pd.read_excel(path)
    else:
        raise ValueError(f"Unsupported tabular format: {path}")

    return clean_columns(df)


def parse_ltown_topology(inp_path: Path) -> dict:
    if not inp_path.exists():
        raise FileNotFoundError(f"Missing network file: {inp_path}")

    data = {
        "junctions": [],
        "pipes": [],
        "reservoirs": [],
        "tanks": [],
        "pumps": [],
        "valves": [],
        "sensors": {
            "PRESSURE SENSOR": [],
            "FLOW SENSOR": [],
            "LEVEL SENSOR": [],
            "AMR": [],
        },
    }

    section = None
    for raw_line in inp_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().upper()
            continue

        upper = line.upper()
        tokens = re.split(r"[\s;,]+", line.lstrip(";").strip())
        elem_id = tokens[0] if tokens else ""

        for tag in data["sensors"]:
            if tag in upper and elem_id and elem_id not in data["sensors"][tag]:
                data["sensors"][tag].append(elem_id)

        if line.startswith(";") or not elem_id:
            continue

        if section == "JUNCTIONS":
            data["junctions"].append(elem_id)
        elif section == "PIPES":
            data["pipes"].append(elem_id)
        elif section == "RESERVOIRS":
            data["reservoirs"].append(elem_id)
        elif section == "TANKS":
            data["tanks"].append(elem_id)
        elif section == "PUMPS":
            data["pumps"].append(elem_id)
        elif section == "VALVES":
            data["valves"].append(elem_id)

    return data


def extract_pipe_leaks(wide: pd.DataFrame, year: int, source_name: str = "") -> pd.DataFrame:
    """One event per pipe from a table with a time index and one column per pipe."""
    rows = []
    for pipe in wide.columns:
        flow = pd.to_numeric(wide[pipe], errors="coerce").fillna(0.0)
        active = flow[flow > 0]
        if active.empty:
            continue
        start, peak = active.index[0], float(active.max())
        rising = flow.loc[start:]
        rows.append(
            {
                "year": year,
                "leak_id": f"{year}_{pipe}",
                "location_id": pipe,
                "start_time": start,
                "half_size_time": rising.index[int(np.argmax(rising.to_numpy() >= peak / 2))],
                "end_time": active.index[-1],
                "flow_value": peak,
                "source_file": source_name or f"{year}_Leakages.csv",
            }
        )
    return pd.DataFrame(rows).sort_values("start_time").reset_index(drop=True)


def build_clean_leaks(dataset_dir: Path, leaks_2018: str, leaks_2019: str) -> pd.DataFrame:
    """One row per leaking pipe. The 2018 repair report is not read here, because
    its times are repair times and the leak files already contain them."""
    parts = []
    for year, name in ((2018, leaks_2018), (2019, leaks_2019)):
        table = read_tabular(dataset_dir / name)
        table["Timestamp"] = pd.to_datetime(table["Timestamp"])
        parts.append(extract_pipe_leaks(table.set_index("Timestamp"), year, name))
    return pd.concat(parts, ignore_index=True)
