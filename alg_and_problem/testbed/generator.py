"""Deterministic Euclidean metric instances with coupled time and energy."""

from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

from .model import validate_instance


SIZES = (10, 50, 100)  # Total vertices: start + bins + destination.
SEEDS = (11, 23, 47)


def generate(v: int, seed: int) -> dict:
    if v < 4:
        raise ValueError("V must be at least 4")
    rng = random.Random(seed)
    positions = [[5.0, 50.0]]
    positions.extend([[rng.uniform(0, 100), rng.uniform(0, 100)] for _ in range(v - 2)])
    positions.append([95.0, 50.0])
    q = [0, *[rng.randint(1, 9) for _ in range(v - 2)], 0]
    capacity = max(max(q), math.floor(sum(q) * 0.35))
    if capacity >= sum(q):
        capacity = sum(q) - 1

    time = [[0.0] * v for _ in range(v)]
    energy = [[0.0] * v for _ in range(v)]
    for i in range(v):
        for j in range(i + 1, v):
            dx = abs(positions[i][0] - positions[j][0])
            dy = abs(positions[i][1] - positions[j][1])
            distance = math.hypot(dx, dy)
            # Both costs describe the same straight segment. Time assumes 0.5 m/s.
            # Energy adds a direction-dependent but still metric component.
            time[i][j] = time[j][i] = distance / 0.5
            energy[i][j] = energy[j][i] = 0.035 * distance + 0.012 * (dx + dy)

    service_time = [0.0, *([2.0] * (v - 2)), 0.0]
    service_energy = [0.0, *([0.1] * (v - 2)), 0.0]
    unload_time, unload_energy = 3.0, 0.2

    # A deterministic all-bin nearest-neighbor tour is an algorithm-independent
    # scale, not a feasible answer (it normally exceeds Q).
    remaining = set(range(1, v - 1))
    last = 0
    ref_time = unload_time
    ref_energy = unload_energy
    while remaining:
        nxt = min(remaining, key=lambda i: (time[last][i], i))
        ref_time += time[last][nxt] + service_time[nxt]
        ref_energy += energy[last][nxt] + service_energy[nxt]
        remaining.remove(nxt)
        last = nxt
    ref_time += time[last][v - 1]
    ref_energy += energy[last][v - 1]

    instance = {
        "schema": 1,
        "V": v,
        "seed": seed,
        "positions_m": positions,
        "q": q,
        "Q": capacity,
        "L_min": 1,
        "time": time,
        "energy": energy,
        "service_time": service_time,
        "service_energy": service_energy,
        "unload_time": unload_time,
        "unload_energy": unload_energy,
        "T_ref": ref_time,
        "E_ref": ref_energy,
        "weights": [0.25, 0.15, 0.60],
    }
    validate_instance(instance)
    return instance


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "instances")
    parser.add_argument("--sizes", type=int, nargs="+", default=SIZES)
    parser.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for v in args.sizes:
        for seed in args.seeds:
            path = args.output / f"V{v}_seed{seed}.json"
            path.write_text(json.dumps(generate(v, seed), separators=(",", ":")), encoding="utf-8")
            print(path)


if __name__ == "__main__":
    main()
