"""One isolated solver invocation. The parent process enforces wall-clock timeout."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

from .model import route_metrics


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: python -m alg_and_problem.testbed.worker ALGORITHM INSTANCE.json")
    name, path = sys.argv[1], Path(sys.argv[2])
    allowed = {
        "greedy",
        "exp_bruteforce",
        "random_search",
        "beam_search",
        "local_search",
        "our_propose",
    }
    if name not in allowed:
        raise ValueError(f"unknown algorithm: {name}")
    instance = json.loads(path.read_text(encoding="utf-8"))
    solver = importlib.import_module(f".{name}.solver", package="alg_and_problem.testbed")
    route = solver.solve(instance)
    metrics = route_metrics(instance, route)
    print(
        json.dumps(
            {
                "route": route,
                "load": metrics.load,
                "time": metrics.time,
                "energy": metrics.energy,
                "objective": metrics.objective,
            },
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
