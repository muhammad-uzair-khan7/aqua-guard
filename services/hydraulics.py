"""Leak location ranking and what-if simulation on the L-Town hydraulic model.

Leak location works by comparison. The model is solved once with a leak at each
junction, which gives the pressure drop every sensor would see. A real event is
then compared with those patterns: quiet-night pressure (01:00 to 04:59) in the
week before the event, minus quiet-night pressure in the nights after it.
"""
from __future__ import annotations

import os
import tempfile
import warnings
from functools import lru_cache

import numpy as np
import pandas as pd
import wntr
from wntr.epanet.toolkit import ENepanet

from services.network_service import load_model, node_areas, pipe_table, sensor_table
from utils.constants import PROCESSED_DIR

NIGHT_HOURS = (1, 2, 3, 4)
NIGHTS_BEFORE = 7   # chosen on the 2018 leaks, then checked on 2019
NIGHTS_AFTER = 3
TEST_LEAK_M3H = 15.0
RELIABLE_LEAK_M3H = 15.0
MIN_SERVICE_PRESSURE_M = 20.0

_EN_EMITTER = 3
_EN_PRESSURE = 11
_EN_INIT_FLOWS = 10


def _pressure_sensors() -> pd.DataFrame:
    table = sensor_table()
    return table[table["sensor_type"] == "pressure"]


@lru_cache(maxsize=1)
def leak_patterns() -> pd.DataFrame:
    """Pressure drop (m) at each pressure sensor for a leak at each junction."""
    path = PROCESSED_DIR / "leak_patterns.parquet"
    if path.is_file():
        return pd.read_parquet(path)

    model = load_model()
    model.options.time.duration = 0
    model.options.time.pattern_start = 3 * 3600
    sensors = _pressure_sensors()
    junctions = model.junction_name_list
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        inp = os.path.join(folder, "network.inp")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            wntr.network.write_inpfile(model, inp, units="CMH")
        engine = ENepanet()
        engine.ENopen(inp, os.path.join(folder, "n.rpt"), os.path.join(folder, "n.bin"))
        try:
            engine.ENopenH()
            sensor_index = [engine.ENgetnodeindex(n) for n in sensors["element_id"]]
            junction_index = [engine.ENgetnodeindex(n) for n in junctions]

            def solve() -> np.ndarray:
                engine.ENinitH(_EN_INIT_FLOWS)
                engine.ENrunH()
                return np.array([engine.ENgetnodevalue(i, _EN_PRESSURE) for i in sensor_index])

            normal = solve()
            pressure = [engine.ENgetnodevalue(i, _EN_PRESSURE) for i in junction_index]
            drops = np.zeros((len(junctions), len(sensors)))
            for row, (index, head) in enumerate(zip(junction_index, pressure)):
                engine.ENsetnodevalue(index, _EN_EMITTER, TEST_LEAK_M3H / np.sqrt(head))
                drops[row] = normal - solve()
                engine.ENsetnodevalue(index, _EN_EMITTER, 0.0)
        finally:
            engine.ENclose()

    patterns = pd.DataFrame(drops, index=junctions, columns=list(sensors["sensor_id"]))
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    patterns.to_parquet(path)
    return patterns


def _night_mean(telemetry: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    sensors = _pressure_sensors()
    window = telemetry.loc[(telemetry.index >= start) & (telemetry.index < end)]
    window = window[window.index.hour.isin(NIGHT_HOURS)]
    values = window[list(sensors["sensor_id"])].copy()
    # Area C pressure follows the tank level, so the level is taken out.
    tank_fed = list(sensors.loc[sensors["zone"] == "Area C", "sensor_id"])
    values[tank_fed] = values[tank_fed].sub(window["level_T1"], axis=0)
    return values.mean()


def rank_leak_locations(
    telemetry: pd.DataFrame, before: pd.Timestamp, after: pd.Timestamp | None = None
) -> dict:
    """Ranks every pipe by how well a leak there explains the pressure change.

    ``before`` is when the event started. ``after`` is when to start measuring
    its effect, and is the same moment unless the leak grew slowly.
    """
    before = pd.Timestamp(before)
    after = pd.Timestamp(after) if after is not None else before
    history_start = before - pd.Timedelta(days=NIGHTS_BEFORE)
    if history_start < telemetry.index[0]:
        raise ValueError(f"At least {NIGHTS_BEFORE} days of readings are needed before the event.")
    end = min(after + pd.Timedelta(days=NIGHTS_AFTER), telemetry.index[-1])
    night = telemetry.loc[(telemetry.index >= after) & (telemetry.index <= end)]
    night = night[night.index.hour.isin(NIGHT_HOURS)]
    if len(night) < 12 * len(NIGHT_HOURS):
        raise ValueError("One full night of readings after the event is needed first.")

    drop = _night_mean(telemetry, history_start, before) - _night_mean(telemetry, after, end)
    patterns = leak_patterns()
    centred = patterns.to_numpy() - patterns.to_numpy().mean(axis=1, keepdims=True)
    change = drop[patterns.columns].to_numpy()
    change = change - change.mean()
    strength = np.linalg.norm(centred, axis=1)
    match = centred @ change / (strength * np.linalg.norm(change) + 1e-12)
    size = TEST_LEAK_M3H * (centred @ change) / (strength**2 + 1e-12)

    by_node = pd.DataFrame({"match": match, "size": size}, index=patterns.index)
    pipes = pipe_table()
    pipes = pipes[pipes["area"] != "Inlet"].copy()
    ends = pd.DataFrame({side: pipes[side].map(by_node["match"]) for side in ("start", "end")})
    pipes = pipes[ends.notna().any(axis=1)]
    ends = ends.loc[pipes.index]
    pipes["match"] = ends.max(axis=1)
    pipes["node_id"] = np.where(ends.idxmax(axis=1) == "start", pipes["start"], pipes["end"])
    ranking = pipes.sort_values("match", ascending=False).reset_index()
    ranking.insert(0, "rank", range(1, len(ranking) + 1))

    best = ranking.iloc[0]
    leak_size = float(by_node.loc[best["node_id"], "size"])
    return {
        "ranking": ranking[["rank", "pipe_id", "node_id", "area", "match", "length_m"]],
        "node_match": by_node["match"],
        "best_node": best["node_id"],
        "leak_size_m3h": leak_size,
        "nights_used": round(len(night) / (12 * len(NIGHT_HOURS))),
        "weak": leak_size < RELIABLE_LEAK_M3H or float(best["match"]) < 0.8,
    }


def _simulate(model) -> tuple[pd.Series, pd.Series]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            result = wntr.sim.EpanetSimulator(model).run_sim(
                file_prefix=os.path.join(folder, "run")
            )
    return result.node["pressure"].iloc[0], result.link["flowrate"].iloc[0] * 3600


def what_if(
    hour: int = 8,
    demand_multiplier: float = 1.0,
    leak_pipe: str | None = None,
    leak_m3h: float = 0.0,
    closed_pipe: str | None = None,
) -> dict:
    """Solves the network at one hour, with and without the chosen changes."""

    def prepare():
        model = load_model()
        model.options.time.duration = 0
        model.options.time.pattern_start = hour * 3600
        return model

    normal_pressure, normal_flow = _simulate(prepare())
    model = prepare()
    model.options.hydraulic.demand_multiplier = demand_multiplier
    if leak_pipe and leak_m3h > 0:
        node = pipe_table().loc[leak_pipe, "start"]
        # An emitter releases coefficient * sqrt(pressure), like a real hole.
        model.get_node(node).emitter_coefficient = (leak_m3h / 3600) / np.sqrt(normal_pressure[node])
    if closed_pipe:
        model.get_link(closed_pipe).initial_status = "Closed"
    pressure, flow = _simulate(model)

    junctions = model.junction_name_list
    nodes = pd.DataFrame(
        {
            "area": pd.Series(node_areas()),
            "normal_m": normal_pressure,
            "scenario_m": pressure,
        }
    ).loc[junctions]
    nodes["change_m"] = nodes["scenario_m"] - nodes["normal_m"]
    # EPANET reports large negative pressure where water can no longer arrive.
    nodes["cut_off"] = nodes["scenario_m"] < 0
    nodes["low"] = (nodes["scenario_m"] < MIN_SERVICE_PRESSURE_M) & ~nodes["cut_off"]
    return {
        "nodes": nodes,
        "inflow_normal": float(normal_flow[["p227", "p235"]].sum()),
        "inflow_scenario": float(flow[["p227", "p235"]].sum()),
    }
