"""Shared instance format, objective, and strict solution validation."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Metrics:
    load: int
    time: float
    energy: float
    objective: float


def route_metrics(instance: dict, route: list[int] | tuple[int, ...]) -> Metrics:
    """Evaluate a route, rejecting any invalid or infeasible answer."""
    v = instance["V"]
    if len(route) < 3 or route[0] != 0 or route[-1] != v - 1:
        raise ValueError("route must start at 0, visit a bin, and end at V-1")
    bins = route[1:-1]
    if any(type(i) is not int or i < 1 or i > v - 2 for i in bins):
        raise ValueError("route contains a non-bin vertex")
    if len(bins) != len(set(bins)):
        raise ValueError("route visits a bin more than once")
    load = sum(instance["q"][i] for i in bins)
    if not instance["L_min"] <= load <= instance["Q"]:
        raise ValueError("route violates the load bounds")
    travel_time = sum(instance["time"][a][b] for a, b in zip(route, route[1:]))
    travel_energy = sum(instance["energy"][a][b] for a, b in zip(route, route[1:]))
    total_time = travel_time + sum(instance["service_time"][i] for i in bins)
    total_time += instance["unload_time"]
    total_energy = travel_energy + sum(instance["service_energy"][i] for i in bins)
    total_energy += instance["unload_energy"]
    wt, we, wl = instance["weights"]
    score = (
        wt * total_time / instance["T_ref"]
        + we * total_energy / instance["E_ref"]
        + wl * (1 - load / instance["Q"])
    )
    if not all(isfinite(x) for x in (total_time, total_energy, score)):
        raise ValueError("non-finite metric")
    return Metrics(load, total_time, total_energy, score)


def score(instance: dict, bins: list[int] | tuple[int, ...]) -> float:
    return route_metrics(instance, [0, *bins, instance["V"] - 1]).objective


def insertion_delta(instance: dict, bins: list[int], index: int, candidate: int) -> float:
    """Exact weighted-objective change for inserting a bin at index."""
    before = 0 if index == 0 else bins[index - 1]
    after = instance["V"] - 1 if index == len(bins) else bins[index]
    t = instance["time"]
    e = instance["energy"]
    dt = t[before][candidate] + t[candidate][after] - t[before][after]
    de = e[before][candidate] + e[candidate][after] - e[before][after]
    wt, we, wl = instance["weights"]
    return (
        wt * (dt + instance["service_time"][candidate]) / instance["T_ref"]
        + we * (de + instance["service_energy"][candidate]) / instance["E_ref"]
        - wl * instance["q"][candidate] / instance["Q"]
    )


def validate_instance(instance: dict) -> None:
    """Check the JSON schema and the metric property within numeric tolerance."""
    v = instance["V"]
    assert v >= 3
    assert len(instance["q"]) == v
    assert len(instance["time"]) == len(instance["energy"]) == v
    assert len(instance["service_time"]) == len(instance["service_energy"]) == v
    assert instance["q"][0] == instance["q"][-1] == 0
    assert all(isinstance(x, int) and x > 0 for x in instance["q"][1:-1])
    assert sum(instance["q"]) > instance["Q"] >= max(instance["q"])
    assert 1 <= instance["L_min"] <= instance["Q"]
    assert instance["T_ref"] > 0 and instance["E_ref"] > 0
    assert len(instance["weights"]) == 3
    assert all(x >= 0 for x in instance["weights"])
    assert abs(sum(instance["weights"]) - 1) < 1e-12
    for name in ("time", "energy"):
        m = instance[name]
        assert all(len(row) == v for row in m)
        for i in range(v):
            assert abs(m[i][i]) < 1e-10
            for j in range(v):
                assert m[i][j] >= 0
                assert abs(m[i][j] - m[j][i]) < 1e-9
                for k in range(v):
                    assert m[i][k] <= m[i][j] + m[j][k] + 1e-8
