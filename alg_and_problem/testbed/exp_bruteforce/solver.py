"""Enumerate every capacity-feasible nonempty ordered subset; exponential."""

from ..model import score


def solve(instance: dict) -> list[int]:
    n = instance["V"] - 2
    q = instance["q"]
    capacity = instance["Q"]
    chosen: list[int] = []
    best_route: list[int] | None = None
    best_score = float("inf")

    def visit(load: int, used: int) -> None:
        nonlocal best_route, best_score
        if chosen:
            current = score(instance, chosen)
            if current < best_score - 1e-12:
                best_score = current
                best_route = chosen.copy()
        for i in range(1, n + 1):
            bit = 1 << (i - 1)
            if used & bit or load + q[i] > capacity:
                continue
            chosen.append(i)
            visit(load + q[i], used | bit)
            chosen.pop()

    visit(0, 0)
    if best_route is None:
        raise ValueError("no feasible bin")
    return [0, *best_route, instance["V"] - 1]
