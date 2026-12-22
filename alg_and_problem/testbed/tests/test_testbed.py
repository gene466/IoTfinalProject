from __future__ import annotations

import itertools
import json
import tempfile
import unittest
from pathlib import Path

from ..beam_search.solver import solve as beam
from ..exp_bruteforce.solver import solve as exact
from ..generator import generate
from ..greedy.solver import solve as greedy
from ..local_search.solver import solve as local
from ..model import route_metrics, validate_instance
from ..our_propose.solver import solve as proposed
from ..random_search.solver import solve as random_search
from ..runner import run_one


class TestTestbed(unittest.TestCase):
    def test_generator_reproducible_and_metric(self) -> None:
        for v in (10, 50, 100):
            instance = generate(v, 11)
            self.assertEqual(instance, generate(v, 11))
            self.assertGreater(sum(instance["q"]), instance["Q"])
            validate_instance(instance)

    def test_exact_matches_independent_enumeration(self) -> None:
        instance = generate(6, 23)
        all_bins = range(1, instance["V"] - 1)
        optimum = float("inf")
        for length in range(1, len(all_bins) + 1):
            for ordering in itertools.permutations(all_bins, length):
                route = [0, *ordering, instance["V"] - 1]
                try:
                    optimum = min(optimum, route_metrics(instance, route).objective)
                except ValueError:
                    pass
        actual = route_metrics(instance, exact(instance)).objective
        self.assertAlmostEqual(actual, optimum)

    def test_all_solvers_return_feasible_routes(self) -> None:
        instance = generate(10, 47)
        exact_score = route_metrics(instance, exact(instance)).objective
        for solver in (greedy, random_search, beam, local, proposed):
            with self.subTest(solver=solver.__module__):
                metrics = route_metrics(instance, solver(instance))
                self.assertGreaterEqual(metrics.objective + 1e-10, exact_score)

    def test_invalid_route_rejected(self) -> None:
        instance = generate(10, 11)
        with self.assertRaises(ValueError):
            route_metrics(instance, [0, 1, 1, 9])
        with self.assertRaises(ValueError):
            route_metrics(instance, [0, 9])

    def test_wall_timeout_is_failure(self) -> None:
        instance = generate(50, 11)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "case.json"
            path.write_text(json.dumps(instance), encoding="utf-8")
            result = run_one("exp_bruteforce", instance, path, 0.001)
        self.assertEqual(result["status"], "failed")
        self.assertIn("timeout", result["error"])
        self.assertEqual(result["objective"], "")


if __name__ == "__main__":
    unittest.main()
