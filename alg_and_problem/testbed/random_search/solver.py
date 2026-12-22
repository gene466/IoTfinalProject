"""Sample shuffled bin orders and keep the best feasible prefix."""

import random

from ..model import insertion_delta


def solve(instance: dict) -> list[int]:
    rng = random.Random(instance["seed"] + 1009)
    n = instance["V"] - 2
    q = instance["q"]
    wt, we, wl = instance["weights"]
    base = (
        wt * (instance["time"][0][-1] + instance["unload_time"]) / instance["T_ref"]
        + we * (instance["energy"][0][-1] + instance["unload_energy"]) / instance["E_ref"]
        + wl
    )
    best: list[int] = []
    best_score = float("inf")
    order = list(range(1, n + 1))
    for _ in range(300):
        rng.shuffle(order)
        route: list[int] = []
        load = 0
        current = base
        for i in order:
            if load + q[i] > instance["Q"]:
                continue
            current += insertion_delta(instance, route, len(route), i)
            route.append(i)
            load += q[i]
            if current < best_score - 1e-12:
                best_score = current
                best = route.copy()
    return [0, *best, instance["V"] - 1]
