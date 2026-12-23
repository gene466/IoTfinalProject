"""Cross-score observed routes and generate reproducible editorial charts."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .generator import generate
from .model import route_metrics
from .weight_study import SCENARIOS

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
FIGURES = ROOT.parent / "figures"
BLUE, GRAPHITE, GRID = "#2F6BFF", "#2B2B2B", "#E6EAF2"


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def style() -> None:
    plt.rcParams.update({
        "font.family": "Arial",
        "font.size": 13,
        "axes.edgecolor": GRID,
        "axes.labelcolor": GRAPHITE,
        "xtick.color": GRAPHITE,
        "ytick.color": GRAPHITE,
        "text.color": GRAPHITE,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    })


def best_from_pool(baseline: list[dict], sensitivity: list[dict]) -> list[dict]:
    pool = defaultdict(set)
    for row in [*baseline, *sensitivity]:
        if row["status"] == "ok":
            pool[(int(row["V"]), int(row["seed"]))].add(tuple(json.loads(row["route"])))
    output = []
    for (v, seed), routes in sorted(pool.items()):
        base = generate(v, seed)
        for scenario, weights in SCENARIOS.items():
            instance = dict(base, weights=list(weights))
            scored = [(route_metrics(instance, route), route) for route in routes]
            best, route = min(scored, key=lambda x: x[0].objective)
            output.append({
                "V": v, "seed": seed, "scenario": scenario,
                "objective": round(best.objective, 8),
                "time_s": round(best.time, 5),
                "energy_Wh": round(best.energy, 5),
                "load": best.load, "fill_ratio": round(best.load / base["Q"], 6),
                "pool_size": len(routes),
                "route": json.dumps(route, separators=(",", ":")),
            })
    path = RESULTS / "weight_pool_best.csv"
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(output[0]))
        writer.writeheader()
        writer.writerows(output)
    return output


def baseline_chart(rows: list[dict]) -> None:
    names = ["greedy", "random_search", "beam_search", "local_search", "our_propose", "exp_bruteforce"]
    labels = ["Greedy", "Random", "Beam", "Local", "Proposed", "Exact"]
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5), sharey=True)
    for ax, v in zip(axes, (10, 50, 100)):
        values = []
        for name in names:
            matches = [float(r["objective"]) for r in rows if int(r["V"]) == v
                       and r["algorithm"] == name and r["status"] == "ok"]
            values.append(mean(matches) if matches else None)
        for i, value in enumerate(values):
            if value is None:
                ax.text(i, 0.012, "timeout", ha="center", va="bottom",
                        rotation=90, fontsize=10, color="#6B6B6B")
            else:
                ax.bar(i, value, color=BLUE if names[i] == "our_propose" else GRAPHITE,
                       width=0.7, alpha=1 if names[i] == "our_propose" else 0.65)
        ax.set_xticks(range(len(names)), labels, rotation=48, ha="right", fontsize=10)
        ax.set_title(f"V = {v}", fontsize=19, fontweight="bold", loc="left", pad=16)
        ax.set_ylim(0, 0.58)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right", "left"]].set_visible(False)
    axes[0].set_ylabel("Mean objective J  /  lower is better", fontsize=12)
    fig.suptitle("Three scales. One 3-second deadline.", x=0.04, ha="left",
                 fontsize=24, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    fig.savefig(FIGURES / "baseline_objective.png", dpi=180)
    plt.close(fig)


def weight_chart(rows: list[dict]) -> None:
    names = list(SCENARIOS)
    labels = ["Balanced", "Time", "Energy", "Load", "Cost"]
    subset = [r for r in rows if int(r["V"]) == 100]
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    metrics = [
        ("fill_ratio", "Fill rate", 100, "%"),
        ("time_s", "Trip time", 1, "s"),
        ("energy_Wh", "Energy", 1, "Wh"),
    ]
    for ax, (key, title, factor, unit) in zip(axes, metrics):
        vals = [mean(float(r[key]) for r in subset if r["scenario"] == name) * factor
                for name in names]
        ax.bar(range(5), vals, color=[BLUE if name == "balanced" else "#777777" for name in names],
               width=0.7)
        ax.set_xticks(range(5), labels, rotation=40, ha="right", fontsize=10)
        ax.set_title(f"{title} ({unit})", fontsize=18, fontweight="bold", loc="left", pad=16)
        ax.grid(axis="y", color=GRID)
        ax.set_axisbelow(True)
        ax.spines[["top", "right", "left"]].set_visible(False)
    fig.suptitle("Best observed route for each preference  /  V = 100",
                 x=0.04, ha="left", fontsize=22, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    fig.savefig(FIGURES / "weight_sensitivity.png", dpi=180)
    plt.close(fig)


def pareto_chart(rows: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(10, 6))
    for name in SCENARIOS:
        subset = [r for r in rows if int(r["V"]) == 100 and r["scenario"] == name]
        x = mean(float(r["time_s"]) for r in subset)
        y = 100 * mean(float(r["fill_ratio"]) for r in subset)
        ax.scatter(x, y, s=115, color=BLUE if name == "balanced" else GRAPHITE,
                   alpha=1 if name == "balanced" else .7)
        ax.annotate(name.replace("_", " ").title(), (x, y), xytext=(6, 5),
                    textcoords="offset points", fontsize=11)
    ax.set(xlabel="Mean trip time  (s)  /  lower is better",
           ylabel="Mean fill rate  (%)  /  higher is better",
           xlim=(170, 780), ylim=(25, 106))
    ax.grid(color=GRID)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle("The trade-off is a frontier, not one magic number",
                 x=0.08, ha="left", fontsize=22, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.91))
    fig.savefig(FIGURES / "time_fill_tradeoff.png", dpi=180)
    plt.close(fig)


def main() -> None:
    style()
    FIGURES.mkdir(exist_ok=True)
    baseline = read_csv(RESULTS / "baseline.csv")
    sensitivity = read_csv(RESULTS / "weight_sensitivity.csv")
    pooled = best_from_pool(baseline, sensitivity)
    baseline_chart(baseline)
    weight_chart(pooled)
    pareto_chart(pooled)
    print(f"Saved pooled scores and 3 charts in {FIGURES}")


if __name__ == "__main__":
    main()
