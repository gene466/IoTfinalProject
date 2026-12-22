"""Choose the best feasible next bin by immediate objective change."""

from ..model import insertion_delta


def solve(instance: dict) -> list[int]:
    bins: list[int] = []
    load = 0
    q = instance["q"]
    while True:
        candidates = [
            (insertion_delta(instance, bins, len(bins), i), i)
            for i in range(1, instance["V"] - 1)
            if i not in bins and load + q[i] <= instance["Q"]
        ]
        if not candidates:
            break
        delta, chosen = min(candidates)
        if bins and delta >= -1e-12:
            break
        bins.append(chosen)
        load += q[chosen]
    return [0, *bins, instance["V"] - 1]
