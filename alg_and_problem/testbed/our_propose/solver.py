"""Capacity-aware multi-start insertion, followed by local route improvement.

This is an experimental proposal, not a claim of optimality or approximation ratio.
"""

from ..local_search.solver import improve
from ..model import insertion_delta, score


def _construct(instance: dict, first: int) -> list[int]:
    route = [first]
    load = instance["q"][first]
    q = instance["q"]
    while True:
        best_rank = float("inf")
        best_move: tuple[int, int, float] | None = None
        for i in range(1, instance["V"] - 1):
            if i in route or load + q[i] > instance["Q"]:
                continue
            costs = sorted(
                (insertion_delta(instance, route, pos, i), pos)
                for pos in range(len(route) + 1)
            )
            delta, pos = costs[0]
            if delta >= -1e-12:
                continue
            regret = costs[1][0] - delta if len(costs) > 1 else 0
            rank = delta - 0.08 * regret
            if rank < best_rank:
                best_rank = rank
                best_move = (i, pos, delta)
        if best_move is None:
            break
        i, pos, _ = best_move
        route.insert(pos, i)
        load += q[i]
    return route


def solve(instance: dict) -> list[int]:
    starts = sorted(
        (
            insertion_delta(instance, [], 0, i),
            i,
        )
        for i in range(1, instance["V"] - 1)
        if instance["q"][i] <= instance["Q"]
    )
    if not starts:
        raise ValueError("no feasible bin")
    count = 4 if instance["V"] <= 10 else 3
    best: list[int] = []
    best_score = float("inf")
    for _, first in starts[:count]:
        built = _construct(instance, first)
        refined = improve(instance, built, max_rounds=5 if instance["V"] <= 10 else 4)
        value = score(instance, refined)
        if value < best_score - 1e-12:
            best_score, best = value, refined
    return [0, *best, instance["V"] - 1]
