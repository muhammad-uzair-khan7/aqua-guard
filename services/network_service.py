"""The L-Town network: topology, pressure areas, verified sensor positions, leaks.

Everything here is read from L-TOWN.inp and the benchmark's leak files. Nothing
is invented: a sensor's pipes are the pipes joined to its node in the model, and
an area is a part of the network separated by a valve or the pump.
"""
from __future__ import annotations

import warnings
from functools import lru_cache

import networkx as nx
import pandas as pd
import wntr

from mohd_network.parse_network_and_leaks import extract_pipe_leaks, parse_ltown_topology
from services.pipeline import processed_path
from utils.constants import NETWORK_FILE


@lru_cache(maxsize=1)
def topology() -> dict:
    """Element and sensor inventory from Mohammed's EPANET parser."""
    return parse_ltown_topology(NETWORK_FILE)


def load_model() -> wntr.network.WaterNetworkModel:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return wntr.network.WaterNetworkModel(str(NETWORK_FILE))


@lru_cache(maxsize=1)
def pipe_table() -> pd.DataFrame:
    model = load_model()
    areas = node_areas()
    rows = [
        {
            "pipe_id": name,
            "start": pipe.start_node_name,
            "end": pipe.end_node_name,
            "length_m": pipe.length,
            "diameter_mm": round(pipe.diameter * 1000),
            "area": areas[pipe.start_node_name],
        }
        for name, pipe in model.pipes()
    ]
    return pd.DataFrame(rows).set_index("pipe_id")


@lru_cache(maxsize=1)
def pipe_graph() -> nx.Graph:
    """Pipes only. Valves and the pump are left out, so areas are separate."""
    graph = nx.Graph()
    for name, pipe in load_model().pipes():
        graph.add_edge(
            pipe.start_node_name, pipe.end_node_name, pipe_id=name, weight=pipe.length
        )
    return graph


@lru_cache(maxsize=1)
def node_areas() -> dict[str, str]:
    """Area C is fed by tank T1, Area B sits behind PRV-3, Area A is the rest."""
    behind_prv3 = load_model().get_link("PRV-3").end_node_name
    areas = {}
    for part in nx.connected_components(pipe_graph()):
        if "T1" in part:
            name = "Area C"
        elif behind_prv3 in part:
            name = "Area B"
        elif part & {"R1", "R2"}:
            name = "Inlet"
        else:
            name = "Area A"
        areas.update(dict.fromkeys(part, name))
    return areas


@lru_cache(maxsize=1)
def node_positions() -> dict[str, tuple[float, float]]:
    return {name: node.coordinates for name, node in load_model().nodes()}


@lru_cache(maxsize=1)
def sensor_table() -> pd.DataFrame:
    """One row for each of the 119 measured channels, linked through the model."""
    units = {"pressure": "m", "demand": "L/h", "flow": "m³/h", "water_level": "m"}
    model, graph = load_model(), pipe_graph()
    areas, positions = node_areas(), node_positions()
    sensors = topology()["sensors"]
    channels = (
        [("water_level", "level", e) for e in sensors["LEVEL SENSOR"]]
        + [("flow", "flow", e) for e in sensors["FLOW SENSOR"]]
        + [("pressure", "pressure", e) for e in sensors["PRESSURE SENSOR"]]
        + [("demand", "demand", e) for e in sensors["AMR"]]
    )
    rows = []
    for sensor_type, prefix, element in channels:
        if sensor_type == "flow":
            link = model.get_link(element)
            node = link.start_node_name
            pipes = element
        else:
            node = element
            pipes = ", ".join(sorted(d["pipe_id"] for _, _, d in graph.edges(node, data=True)))
        rows.append(
            {
                "sensor_id": f"{prefix}_{element}",
                "element_id": element,
                "sensor_type": sensor_type,
                "unit": units[sensor_type],
                "zone": areas[node],
                "linked_pipe": pipes,
                "node_id": node,
                "x_coord": positions[node][0],
                "y_coord": positions[node][1],
                "status": "Active",
            }
        )
    return pd.DataFrame(rows)


def leak_events(year: int) -> pd.DataFrame:
    """Every real leak in the benchmark: pipe, start, end and peak size."""
    events = extract_pipe_leaks(pd.read_parquet(processed_path(year, "leaks")), year)
    events["area"] = events["location_id"].map(pipe_table()["area"])
    return events


def pipe_distance_m(node: str, pipe_id: str) -> float | None:
    """Shortest distance along pipes, or None when a valve or pump lies between."""
    pipe = pipe_table().loc[pipe_id]
    lengths = nx.single_source_dijkstra_path_length(pipe_graph(), node)
    found = [lengths[n] for n in (pipe["start"], pipe["end"]) if n in lengths]
    return min(found) if found else None
