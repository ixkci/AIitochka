"""Check solver contracts, budget limits, and optional pipeline integration."""

from __future__ import annotations

import json
import sys
from importlib.util import find_spec
from pathlib import Path
from random import Random
from types import ModuleType

import pytest

from stubs import StubEvaluator, StubPlan, StubProblem, StubStop

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from scooters.algorithms import ALGOS, base
from scooters.algorithms.base import Budget, random_move


@pytest.fixture
def toy_adapters(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Supply the external adapters and record which case official greedy receives."""
    greedy_cases: list[dict] = []
    benchmark = ModuleType("benchmark")
    io = ModuleType("scooters.io")

    def greedy(case: dict) -> dict:
        greedy_cases.append(case)
        return {
            "routes": [
                {
                    "truck_id": tid,
                    "stops": [
                        {"station_id": source, "pickup": quantity},
                        {"station_id": destination, "drop": quantity},
                    ],
                }
                for tid, source, destination, quantity in (("v0", "a", "d", 4), ("v1", "c", "b", 3))
            ]
        }

    def from_official(solution: dict) -> StubPlan:
        return {
            route["truck_id"]: [StubStop(**stop) for stop in route["stops"]]
            for route in solution["routes"]
        }

    benchmark.greedy = greedy
    io.from_official = from_official
    monkeypatch.setitem(sys.modules, "benchmark", benchmark)
    monkeypatch.setitem(sys.modules, "scooters.io", io)
    return greedy_cases


@pytest.mark.parametrize("name", ALGOS)
def test_valid_result(name: str, toy_adapters: list[dict]) -> None:
    problem, ev = StubProblem(), StubEvaluator()
    result = ALGOS[name].solve(problem, ev, Random(7), Budget(max_evals=300))
    assert (result.order is None) != (result.plan is None)
    plan = result.plan
    if result.order is not None:
        assert sorted(result.order) == list(range(ev.n_tasks))
        plan = ev.decode(result.order)
    assert plan is not None
    assert plan.keys() == {"v0", "v1"}

    stock = {item["id"]: item["available"] for item in problem.case["stations"]}
    targets = {item["id"]: item["target"] for item in problem.case["stations"]}
    for truck in problem.case["trucks"]:
        load = truck["initial_load"]
        for stop in plan[truck["id"]]:
            assert isinstance(stop.pickup, int) and stop.pickup >= 0
            assert isinstance(stop.drop, int) and 0 <= stop.drop <= load
            load += stop.pickup - stop.drop
            stock[stop.station_id] += stop.drop - stop.pickup
            assert 0 <= load <= truck["capacity"]
            assert stock[stop.station_id] >= 0
        assert load == 0
    assert stock == targets
    if name == "official_greedy":
        assert len(toy_adapters) == 1 and toy_adapters[0] is problem.case
    if name == "nearest":
        assert plan["v0"][0] == StubStop("a", pickup=4)


@pytest.mark.parametrize("a_km,c_minutes", [(2.0, 3.0), (1.0, 1.0)])
def test_nearest_prioritizes_distance_then_minutes(
    a_km: float, c_minutes: float, toy_adapters: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    problem = StubProblem()
    monkeypatch.setattr(problem, "km", lambda start, end: a_km if (start, end) == ("X", "A") else 1.0)
    monkeypatch.setattr(
        problem, "minutes", lambda start, end: {("X", "A"): 2.0, ("X", "C"): c_minutes}.get((start, end), 1.0)
    )
    result = ALGOS["nearest"].solve(problem, StubEvaluator(), Random(7), Budget())
    assert result.plan is not None
    assert result.plan["v0"][0] == StubStop("c", pickup=3)


@pytest.mark.parametrize("name", ALGOS)
def test_determinism(name: str, toy_adapters: list[dict]) -> None:
    problem = StubProblem()
    budget = Budget(max_evals=300)
    first = ALGOS[name].solve(problem, StubEvaluator(), Random(7), budget)
    second = ALGOS[name].solve(problem, StubEvaluator(), Random(7), budget)
    assert first == second


@pytest.mark.parametrize("name", ("hill_climber", "simulated_annealing", "genetic"))
def test_search_quality_budget_and_history(name: str) -> None:
    ev = StubEvaluator()
    result = ALGOS[name].solve(StubProblem(), ev, Random(7), Budget(max_evals=300))
    assert 1 <= result.evals == ev.calls <= 300
    assert result.order is not None
    greedy_order = ev.greedy_order()
    assert ev.metrics(result.order) <= ev.metrics(greedy_order)
    baseline = ev.cost(greedy_order)
    best_cost = ev.cost(result.order)
    assert best_cost <= baseline
    assert result.history[0] == (0, baseline)
    assert result.history[-1][1] == best_cost
    for (previous_eval, previous_cost), (current_eval, current_cost) in zip(result.history, result.history[1:]):
        assert previous_eval < current_eval <= result.evals
        assert current_cost <= previous_cost
    if name == "genetic":
        assert set(range(40, result.evals + 1, 38)) <= {evals for evals, _ in result.history}


@pytest.mark.parametrize("name", ("hill_climber", "simulated_annealing", "genetic"))
def test_search_stops_after_time_limit(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    problem, ev = StubProblem(), StubEvaluator()
    monkeypatch.setattr(base, "monotonic", lambda: float(ev.calls))
    result = ALGOS[name].solve(problem, ev, Random(7), Budget(max_evals=300, time_limit_s=1))
    assert result.evals == ev.calls == 1
    assert result.order == ev.greedy_order()
    assert result.history == [(0, 12.2)]


@pytest.mark.parametrize("name", ("hill_climber", "simulated_annealing", "genetic"))
def test_no_evaluations_with_zero_budget(name: str) -> None:
    ev = StubEvaluator()
    result = ALGOS[name].solve(StubProblem(), ev, Random(7), Budget(max_evals=0))
    assert result.evals == ev.calls == 0
    assert result.order == ev.greedy_order()
    assert result.history == []


def test_registry() -> None:
    expected = {
        "official_greedy": ("OfficialGreedy", False),
        "nearest": ("Nearest", False),
        "hill_climber": ("HillClimber", True),
        "simulated_annealing": ("SimulatedAnnealing", True),
        "genetic": ("Genetic", True),
    }
    assert ALGOS.keys() == expected.keys()
    for name, solver in ALGOS.items():
        assert solver.name == name
        assert (type(solver).__name__, solver.stochastic) == expected[name]


def test_random_move_returns_new_permutation() -> None:
    order = list(range(7))
    rng = Random(7)
    for _ in range(30):
        moved = random_move(order, rng)
        assert moved is not order and moved != order
        assert sorted(moved) == order == list(range(7))


@pytest.mark.integration
@pytest.mark.parametrize("case_id", ("edge_single_transfer", "hard_daytime_s11"))
def test_pipeline_completes_benchmark_case(case_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    if find_spec("scooters.pipeline") is None:
        pytest.skip("The role 1B pipeline is not available")

    benchmark_dir = ROOT / "benchmarks_v2"
    case_path = benchmark_dir / "cases" / f"{case_id}.json"
    assert case_path.is_file(), f"Missing benchmark case: {case_path}"
    monkeypatch.syspath_prepend(str(benchmark_dir))
    from scooters.pipeline import run_pipeline

    # ASSUMPTION: The pipeline takes the parsed benchmark case as its first argument.
    case = json.loads(case_path.read_text(encoding="utf-8-sig"))
    result = run_pipeline(case, "hill_climber", 7, "km", "known", budget=Budget(max_evals=300))
    assert result.metrics["complete"] is True
