"""Best-improvement insertion, deletion, exchange, and 2-opt."""

from ..greedy.solver import solve as greedy_solve
from ..model import score


def improve(instance: dict, initial: list[int], max_rounds: int = 6) -> list[int]:
    route = initial.copy()
    q = instance["q"]
    for _ in range(max_rounds):
        incumbent = score(instance, route)
        best_score = incumbent
        best_route = route
        load = sum(q[i] for i in route)
        unused = [i for i in range(1, instance["V"] - 1) if i not in route]

        def consider(candidate: list[int]) -> None:
            nonlocal best_score, best_route
            value = score(instance, candidate)
            if value < best_score - 1e-12:
                best_score, best_route = value, candidate

        for i in unused:
            if load + q[i] <= instance["Q"]:
                for pos in range(len(route) + 1):
                    consider(route[:pos] + [i] + route[pos:])
        if len(route) > 1:
            for pos in range(len(route)):
                consider(route[:pos] + route[pos + 1 :])
        for old_pos, old in enumerate(route):
            for new in unused:
                if load - q[old] + q[new] <= instance["Q"]:
                    candidate = route.copy()
                    candidate[old_pos] = new
                    consider(candidate)
        for left in range(len(route)):
            for right in range(left + 2, len(route) + 1):
                consider(route[:left] + route[left:right][::-1] + route[right:])
        if best_score >= incumbent - 1e-12:
            break
        route = best_route
    return route


def solve(instance: dict) -> list[int]:
    initial = greedy_solve(instance)[1:-1]
    result = improve(instance, initial)
    return [0, *result, instance["V"] - 1]
