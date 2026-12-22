"""Keep the best partial routes at each depth and expand by append."""

from ..model import insertion_delta


def solve(instance: dict) -> list[int]:
    width = 16
    q = instance["q"]
    wt, we, wl = instance["weights"]
    baseline = (
        wt * (instance["time"][0][-1] + instance["unload_time"]) / instance["T_ref"]
        + we * (instance["energy"][0][-1] + instance["unload_energy"]) / instance["E_ref"]
        + wl
    )
    beam: list[tuple[float, int, tuple[int, ...]]] = [(baseline, 0, ())]
    best_score = float("inf")
    best: tuple[int, ...] = ()
    while beam:
        successors: dict[frozenset[int], tuple[float, int, tuple[int, ...]]] = {}
        for current_score, load, route in beam:
            for i in range(1, instance["V"] - 1):
                if i in route or load + q[i] > instance["Q"]:
                    continue
                new_score = current_score + insertion_delta(instance, list(route), len(route), i)
                new_route = (*route, i)
                if new_score < best_score - 1e-12:
                    best_score, best = new_score, new_route
                key = frozenset(new_route)
                candidate = (new_score, load + q[i], new_route)
                if key not in successors or candidate < successors[key]:
                    successors[key] = candidate
        beam = sorted(successors.values(), key=lambda x: (x[0], x[2]))[:width]
    if not best:
        raise ValueError("no feasible bin")
    return [0, *best, instance["V"] - 1]
