"""Exercise the shared interface of roles 1A, 2 and 3 against v2 data."""

import csv
import json
from copy import deepcopy
from functools import lru_cache
from math import isfinite
from random import Random

import pytest

from role1b_cases import DAYTIME, EDGE_CASES, benchmark_case, road, small_case, station
from scooters.algorithms import ALGOS
from scooters.algorithms.base import Budget
from scooters.cli import CSV_FIELDS, main
from scooters.decoder import Decoder
from scooters.io import benchmark_dir, case_from_dict, from_official, official_benchmark, read_json, save_json
from scooters.pipeline import run_pipeline

TEST_BUDGET = Budget(max_evals=300, time_limit_s=30.0)


@lru_cache(maxsize=1)
def baseline():
    with (benchmark_dir() / "results/baseline.csv").open(encoding="utf-8", newline="") as stream:
        return {row["case_id"]: row for row in csv.DictReader(stream) if row["method"] == "greedy"}


@pytest.mark.parametrize("case_id", DAYTIME)
def test_automatic_adapter_matches_csv_and_explicit_replay_is_complete(case_id):
    data = benchmark_case(case_id)
    benchmark = official_benchmark()
    problem = case_from_dict(data)
    decoder = Decoder(problem, mode="live")
    plan = ALGOS["official_greedy"].solve(decoder.problem, decoder, Random(0), TEST_BUDGET).plan
    expected_plan = benchmark.greedy(data)
    assert plan == from_official(expected_plan)
    automatic = benchmark.evaluate(data, expected_plan)
    assert automatic["complete"] and baseline()[case_id]["complete"] == "True"
    for metric in ("distance_km", "makespan_minutes", "vehicle_minutes"):
        assert automatic[metric] == pytest.approx(float(baseline()[case_id][metric]), abs=0.02)
    explicit = run_pipeline(data, "official_greedy", 0)
    assert explicit.metrics["complete"]
    assert benchmark.evaluate(data, explicit.solution) == explicit.metrics


@pytest.mark.integration
@pytest.mark.parametrize("algo", list(ALGOS))
@pytest.mark.parametrize("case_id", EDGE_CASES + DAYTIME)
def test_every_solver_on_acceptance_sample(case_id, algo):
    data = benchmark_case(case_id)
    benchmark = official_benchmark()
    for mode in (("known", "live") if case_id in EDGE_CASES else ("known",)):
        result = run_pipeline(data, algo, 7, "km", mode, budget=TEST_BUDGET)
        assert result.status == "ok", result.metrics
        assert result.metrics["complete"] is True and result.metrics["unmet_target"] == 0
        assert len(result.solution["routes"]) == len(data["trucks"])
        assert all("edge_ids" in stop for route in result.solution["routes"] for stop in route["stops"])
        assert benchmark.evaluate(data, result.solution) == result.metrics
        assert result.evals <= TEST_BUDGET.max_evals
        if result.history:
            assert all(isfinite(cost) for _, cost in result.history)
            costs = [cost for _, cost in result.history]
            assert costs == sorted(costs, reverse=True)
            if mode == "known":
                greedy_order = run_pipeline(data, algo, 7, budget=Budget(0, 30))
                assert result.metrics["distance_km"] <= greedy_order.metrics["distance_km"] + 1e-9


@pytest.mark.parametrize("algo", [name for name, solver in ALGOS.items() if solver.stochastic])
def test_reproducibility_with_a_fixed_evaluation_limit(algo):
    case = benchmark_case("hard_daytime_s11")
    left = run_pipeline(case, algo, 91, budget=TEST_BUDGET)
    right = run_pipeline(case, algo, 91, budget=TEST_BUDGET)
    assert left.solution == right.solution and left.metrics == right.metrics
    assert left.timeline == right.timeline and left.history == right.history
    assert left.evals == right.evals


def test_live_user_closure_does_not_mutate_case_and_replays_changed_suffix():
    case = benchmark_case("edge_closure_detour")
    events, case["events"] = case["events"], []
    unchanged = deepcopy(case)
    baseline_run = run_pipeline(case, "official_greedy", 0, mode="live")
    live = run_pipeline(case, "official_greedy", 0, mode="live", user_events=events)
    known = run_pipeline(case, "official_greedy", 0, mode="known", user_events=events)
    assert live.replans[0]["old_path"] == ["X_D"]
    assert live.replans[0]["new_path"] == ["X_C", "C_D"]
    assert not baseline_run.replans and not known.replans
    assert baseline_run.metrics["makespan_minutes"] == 4
    assert live.metrics["makespan_minutes"] == 8 and live.metrics["reroute_count"] == 0
    assert live.solution["routes"][0]["stops"][1]["edge_ids"] == ["A_X", "X_C", "C_D"]
    assert [(t["edge_id"], t["load"]) for t in live.timeline if t["type"] == "edge" and t["truck_id"] == "v0"] == [
        ("A_X", 6), ("X_C", 6), ("C_D", 6)]
    assert case == unchanged and events == [{"at_minute": 1, "edge_ids": ["X_D", "D_X"]}]


def test_unrepresentable_replay_reports_error_without_fabricated_solution():
    case = small_case("ABC", [road("ab", "A", "B", 2, 1), road("bc", "B", "C", 2, 1)],
                      [station("a", "A", 150, 140), station("c", "C", 0, 10)],
                      events=[{"at_minute": 1, "edge_ids": ["bc"]}])
    run = run_pipeline(case, "official_greedy", 0, mode="live")
    assert run.status == "error" and run.solution is None
    assert "Unreachable" in run.metrics["error"] and run.replans[0]["new_path"] is None
    partial = run_pipeline(case, "hill_climber", 0)
    assert partial.status == "ok" and not partial.metrics["complete"]


@pytest.mark.parametrize("deadline,events,expected", [
    (20, [], (4, 10)),
    (8, [], (6, 4)),
    (20, [{"at_minute": 2, "edge_ids": ["ab"]}], (6, 4)),
])
def test_distance_routing_respects_deadline_and_known_closures(deadline, events, expected):
    case = small_case("ABD", [road("ad", "A", "D", 4, 6), road("ab", "A", "B", 5, 2),
                             road("bd", "B", "D", 5, 2)],
                      [station("a", "A", 10, 0), station("d", "D", 140, 150)],
                      deadline=deadline, events=events)
    fastest = run_pipeline(case, "genetic", 0, routing="fastest")
    shorter = run_pipeline(case, "genetic", 0)
    assert fastest.metrics["complete"] and shorter.metrics["complete"]
    assert fastest.routing == "fastest"
    assert (fastest.metrics["distance_km"], fastest.metrics["makespan_minutes"]) == (6, 4)
    assert shorter.routing == "distance"
    assert (shorter.metrics["distance_km"], shorter.metrics["makespan_minutes"]) == expected
    assert from_official(shorter.solution) == from_official(fastest.solution)
    assert shorter.metrics == official_benchmark().evaluate(case, shorter.solution)


def test_fixed_route_chooses_where_to_spend_time_slack_jointly():
    case = small_case("ABD", [road("ab_fast", "A", "B", 1, 5), road("ab_short", "A", "B", 5, 4),
                             road("bd_fast", "B", "D", 1, 10), road("bd_short", "B", "D", 5, 1)],
                      [station("b", "B", 10, 0), station("d", "D", 140, 150)], deadline=6)
    for index, node in enumerate(case["nodes"]):
        node.update(x_km=index, y_km=0)
    result = run_pipeline(case, "genetic", 0)
    assert result.metrics["complete"] and result.pathfinding == "astar"
    assert result.solution["routes"][0]["stops"][-1]["edge_ids"] == ["bd_short"]
    assert (result.metrics["distance_km"], result.metrics["makespan_minutes"]) == (6, 6)
    fastest = run_pipeline(case, "genetic", 0, "makespan")
    assert fastest.metrics["complete"]
    assert (fastest.metrics["distance_km"], fastest.metrics["makespan_minutes"]) == (15, 2)


def test_live_detour_uses_distance_within_remaining_deadline():
    case = small_case("AXBD", [road("ax", "A", "X", 2, 1), road("xd", "X", "D", 1, 1),
                               road("fast", "X", "D", 2, 7), road("xb", "X", "B", 3, 2),
                               road("bd", "B", "D", 3, 2)],
                      [station("a", "A", 10, 0), station("d", "D", 140, 150)], deadline=8,
                      events=[{"at_minute": 1, "edge_ids": ["xd"]}])
    run = run_pipeline(case, "genetic", 0, mode="live")
    assert run.metrics["complete"] and (run.metrics["distance_km"], run.metrics["makespan_minutes"]) == (5, 8)
    assert run.replans[0]["old_path"] == ["xd"]
    assert run.replans[0]["new_path"] == ["xb", "bd"]
    assert run.metrics == official_benchmark().evaluate(case, run.solution)


@pytest.mark.parametrize("deadline,expected", [(10, (8, 7)), (11, (5, 11))])
def test_distance_routing_reserves_time_for_all_remaining_stops(deadline, expected):
    case = small_case("ABCD", [road("ab", "A", "B", 2, 5), road("ad", "A", "D", 3, 1),
                              road("db", "D", "B", 3, 1), road("bc", "B", "C", 5, 3)],
                      [station("b", "B", 10, 0), station("c", "C", 140, 150)], deadline=deadline)
    result = run_pipeline(case, "official_greedy", 0, routing="distance")
    assert result.metrics["complete"]
    assert (result.metrics["distance_km"], result.metrics["makespan_minutes"]) == expected
    assert result.metrics == official_benchmark().evaluate(case, result.solution)


def test_distance_routing_uses_an_intermediate_path_when_the_shortest_is_too_late(tmp_path):
    case = small_case("ABCD", [road("ad", "A", "D", 4, 6), road("ab", "A", "B", 5, 2),
                              road("bd", "B", "D", 5, 2), road("ac", "A", "C", 3, 2),
                              road("cd", "C", "D", 4, 3)],
                      [station("a", "A", 10, 0), station("d", "D", 140, 150)], deadline=8)
    case_path, solution_path = tmp_path / "case.json", tmp_path / "solution.json"
    save_json(case, case_path)
    assert main(["solve", str(case_path), "--routing", "distance", "--out", str(solution_path)]) == 0
    solution = read_json(solution_path)
    assert solution["routes"][0]["stops"][-1]["edge_ids"] == ["ac", "cd"]
    metrics = official_benchmark().evaluate(case, solution)
    assert metrics["complete"] and (metrics["distance_km"], metrics["makespan_minutes"]) == (5, 7)


def test_cli_solve_check_and_batch_continue_after_a_bad_case(tmp_path, capsys):
    cases = tmp_path / "cases"
    cases.mkdir()
    path = cases / "single.json"
    data = benchmark_case("edge_single_transfer")
    path.write_text("\ufeff" + json.dumps(data), encoding="utf-8")
    solution = tmp_path / "solution.json"
    assert main(["solve", str(path), "--out", str(solution)]) == 0
    assert "edge_ids" in read_json(solution)["routes"][0]["stops"][0]
    assert main(["check", str(path), str(solution)]) == 0
    assert '"complete": true' in capsys.readouterr().out
    bad = cases / "bad.json"
    save_json({"id": "bad"}, bad)
    assert main(["solve", str(bad), "--out", str(tmp_path / "bad-solution.json")]) == 1
    csv_path = tmp_path / "results.csv"
    assert main(["batch", "--cases", str(cases), "--algos", "official_greedy,nearest", "--seeds", "0,2",
                 "--out", str(csv_path)]) == 0
    with csv_path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert tuple(reader.fieldnames) == CSV_FIELDS
        rows = list(reader)
    assert len(rows) == 8 and sum(row["status"] == "error" and bool(row["error"]) for row in rows) == 4
    assert sum(row["complete"] == "True" for row in rows) == 4
