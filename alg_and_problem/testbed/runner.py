"""Generate instances, run isolated solvers with hard deadlines, and write CSV."""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .generator import SEEDS, SIZES, generate

ALGORITHMS = (
    "greedy",
    "exp_bruteforce",
    "random_search",
    "beam_search",
    "local_search",
    "our_propose",
)
FIELDS = (
    "V",
    "seed",
    "algorithm",
    "status",
    "runtime_s",
    "objective",
    "load",
    "capacity",
    "fill_ratio",
    "route_time_s",
    "route_energy_Wh",
    "route",
    "error",
)
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def run_one(name: str, instance: dict, path: Path, timeout: float) -> dict:
    started = time.perf_counter()
    result = {
        "V": instance["V"],
        "seed": instance["seed"],
        "algorithm": name,
        "status": "failed",
        "runtime_s": "",
        "objective": "",
        "load": "",
        "capacity": instance["Q"],
        "fill_ratio": "",
        "route_time_s": "",
        "route_energy_Wh": "",
        "route": "",
        "error": "",
    }
    try:
        process = subprocess.run(
            [sys.executable, "-m", "alg_and_problem.testbed.worker", name, str(path)],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        result["runtime_s"] = round(time.perf_counter() - started, 4)
        if process.returncode:
            result["error"] = process.stderr.strip().splitlines()[-1][:300] if process.stderr else "worker failed"
            return result
        answer = json.loads(process.stdout)
        result.update(
            status="ok",
            objective=round(answer["objective"], 8),
            load=answer["load"],
            fill_ratio=round(answer["load"] / instance["Q"], 6),
            route_time_s=round(answer["time"], 5),
            route_energy_Wh=round(answer["energy"], 5),
            route=json.dumps(answer["route"], separators=(",", ":")),
        )
    except subprocess.TimeoutExpired:
        result["runtime_s"] = round(time.perf_counter() - started, 4)
        result["error"] = f"timeout>{timeout}s"
    except (OSError, ValueError, KeyError) as exc:
        result["runtime_s"] = round(time.perf_counter() - started, 4)
        result["error"] = str(exc)[:300]
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", default=SIZES)
    parser.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    parser.add_argument("--algorithms", nargs="+", choices=ALGORITHMS, default=ALGORITHMS)
    parser.add_argument("--timeout", type=float, default=3.0, help="seconds per solver and instance")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).parent / "results" / "baseline.csv",
    )
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    rows = []
    with tempfile.TemporaryDirectory(prefix="waste_testbed_") as temporary:
        temporary_path = Path(temporary)
        for v in args.sizes:
            for seed in args.seeds:
                instance = generate(v, seed)
                path = temporary_path / f"V{v}_seed{seed}.json"
                path.write_text(json.dumps(instance, separators=(",", ":")), encoding="utf-8")
                for name in args.algorithms:
                    row = run_one(name, instance, path, args.timeout)
                    rows.append(row)
                    print(
                        f"V={v:3} seed={seed:2} {name:15} "
                        f"{row['status']:6} J={str(row['objective']):>10} "
                        f"fill={str(row['fill_ratio']):>8} runtime={row['runtime_s']}s",
                        flush=True,
                    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {len(rows)} results: {args.output}")


if __name__ == "__main__":
    main()
