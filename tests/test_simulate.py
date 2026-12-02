"""Verify official references and closure timing on fresh counterexamples."""

import pytest

from role1b_cases import EDGE_CASES, benchmark_case, road, small_case, station
from scooters.io import benchmark_dir, case_from_dict, official_benchmark, read_json, to_official
from scooters.model import Stop
from scooters.simulate import simulate, simulate_official


@pytest.mark.parametrize("case_id", EDGE_CASES)
def test_official_reference_metrics(case_id):
    problem = case_from_dict(benchmark_case(case_id))
    ref = read_json(benchmark_dir() / "reference" / f"{case_id}.json")
    actual = simulate_official(problem, ref["solution"])
    for metric, expected in ref["expected"].items():
        assert actual.metrics[metric] == pytest.approx(expected, abs=1e-10)
    assert actual.metrics == official_benchmark().evaluate(problem.case, ref["solution"])


def test_two_closures_preserve_prefix_and_allow_finishing_entered_edge():
    edges = [road("ab", "A", "B", 2, 1), road("bd", "B", "D", 3, 1),
             road("bc", "B", "C", 2, 1), road("cd", "C", "D", 3, 1),
             road("ce", "C", "E", 2, 1), road("ed", "E", "D", 5, 1)]
    events = [{"at_minute": 1, "edge_ids": ["ab"]}, {"at_minute": 2, "edge_ids": ["bd"]},
              {"at_minute": 3, "edge_ids": ["cd"]}]
    data = small_case("ABCDE", edges, [station("a", "A", 150, 144), station("d", "D", 0, 6)], events=events)
    problem = case_from_dict(data)
    plan = {"v0": [Stop("a", pickup=6), Stop("d", drop=6)]}
    uninterrupted = simulate(case_from_dict({**data, "events": []}), plan, "live")
    assert uninterrupted.paths["v0", 1] == ("ab", "bd")
    live = simulate(problem, plan, "live")
    assert live.paths["v0", 1] == ("ab", "bc", "ce", "ed")
    assert [r["old_path"] for r in live.replans] == [["bd"], ["cd"]]
    assert [r["new_path"] for r in live.replans] == [["bc", "cd"], ["ce", "ed"]]
    assert [(r["event_at"], r["t"]) for r in live.replans] == [(2, 2), (3, 4)]
    assert live.metrics["complete"] and live.metrics["makespan_minutes"] == 11
    official = official_benchmark().evaluate(data, to_official(plan, live.paths, problem.trucks))
    assert official["complete"] and official["reroute_count"] == 0
    assert official["distance_km"] == live.metrics["distance_km"] == 4
    assert not simulate(problem, plan, "known").metrics["complete"]


def test_simultaneous_visits_apply_drop_before_pickup_and_share_stock():
    data = small_case("AB", [road("ab", "A", "B", 1, 1)],
                      [station("a", "A", 6, 0), station("b", "B", 144, 150)])
    problem = case_from_dict(data)
    plan = {"v1": [Stop("a", pickup=6), Stop("b", drop=6)],
            "v0": [Stop("a", pickup=6), Stop("a", drop=6, pickup=0)]}
    result = simulate(problem, plan, "live")
    assert [event["truck_id"] for event in result.timeline[:3]] == ["v0", "v0", "v1"]
    assert result.timeline[3]["type"] == "edge" and result.timeline[3]["load"] == 6
    assert result.metrics["complete"]
    plan["v0"] = [Stop("a", pickup=6), Stop("a", pickup=6, drop=6)]
    with pytest.raises(ValueError, match="insufficient stock"):
        simulate(problem, plan, "live")
    plan["v1"] = []
    plan["v0"].append(Stop("b", drop=6))
    assert simulate(problem, plan, "live").metrics["complete"]


def test_closed_explicit_edge_deadline_capacity_and_partial_export():
    data = small_case("AB", [road("ab", "A", "B", 3, 1)],
                      [station("a", "A", 150, 140), station("b", "B", 0, 10)], deadline=2)
    plan = {"v0": [Stop("a", pickup=10), Stop("b", drop=10)]}
    with pytest.raises(ValueError, match="deadline"):
        simulate(case_from_dict(data), plan, "live")
    problem = case_from_dict({**data, "deadline_minutes": 5, "events": [{"at_minute": 1, "edge_ids": ["ab"]}]})
    with pytest.raises(ValueError, match="capacity"):
        simulate(problem, {"v0": [Stop("a", pickup=11)]})
    with pytest.raises(ValueError, match="closed edge"):
        simulate(problem, plan, "known", paths={("v0", 1): ("ab",)})
    with pytest.raises(ValueError, match="does not reach"):
        simulate(problem, plan, "live", paths={("v0", 1): ()})
    with pytest.raises(ValueError, match="Missing executed path"):
        to_official(plan, simulate(problem, plan, "known").paths, problem.trucks)


def test_irrelevant_closure_does_not_log_a_replan():
    case = benchmark_case("edge_closure_detour")
    case["events"] = [{"at_minute": 1, "edge_ids": ["D_B"]}]
    solution = read_json(benchmark_dir() / "reference" / "edge_closure_detour.json")["solution"]
    actual = simulate_official(case_from_dict(case), solution)
    assert actual.replans == [] and actual.metrics["complete"]
    assert actual.paths["v0", 1] == ("A_X", "X_D")
