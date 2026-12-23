"""Re-solve every instance under several objective weight settings."""

from __future__ import annotations

import csv
import json
import tempfile
from pathlib import Path

from .generator import SEEDS, SIZES, generate
from .runner import run_one

HERE = Path(__file__).parent
SCENARIOS = {
    "balanced": (0.25, 0.15, 0.60),
    "time_first": (0.65, 0.10, 0.25),
    "energy_first": (0.10, 0.65, 0.25),
    "load_first": (0.10, 0.10, 0.80),
    "cost_first": (0.45, 0.45, 0.10),
}


def main() -> None:
    sensitivity = []
    with tempfile.TemporaryDirectory(prefix="waste_weights_") as temporary:
        for v in SIZES:
            for seed in SEEDS:
                original = generate(v, seed)
                for scenario, weights in SCENARIOS.items():
                    instance = dict(original, weights=list(weights))
                    path = Path(temporary) / f"V{v}_seed{seed}_{scenario}.json"
                    path.write_text(json.dumps(instance, separators=(",", ":")), encoding="utf-8")
                    result = run_one("our_propose", instance, path, 3.0)
                    result["scenario"] = scenario
                    result["w_T"], result["w_E"], result["w_L"] = weights
                    sensitivity.append(result)
                    print(f"V={v:3} seed={seed:2} {scenario:12} {result['status']:6} "
                          f"fill={result['fill_ratio']} T={result['route_time_s']} "
                          f"E={result['route_energy_Wh']}", flush=True)
    results = HERE / "results"
    results.mkdir(exist_ok=True)
    path = results / "weight_sensitivity.csv"
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(sensitivity[0]))
        writer.writeheader()
        writer.writerows(sensitivity)
    print(f"Saved {len(sensitivity)} rows: {path}")


if __name__ == "__main__":
    main()
