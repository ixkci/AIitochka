"""Verify city dataset generation and the actual stock handoff between periods."""

import pytest
from fastapi.testclient import TestClient

from api.server import app
from innopolis import CASE_DIR, PERIODS
from innopolis import day
from innopolis.build_case import main
from scooters.algorithms import ALGOS
from scooters.algorithms.base import Budget
from scooters.io import case_from_dict, official_benchmark, read_json
from scooters.pipeline import RunResult, run_pipeline


def test_generated_city_cases_are_deterministic_connected_and_balanced(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    main(["--out", str(first)])
    main(["--out", str(second)])
    for period in PERIODS:
        filename = f"innopolis_{period}.json"
        assert (first / filename).read_bytes() == (second / filename).read_bytes() == (CASE_DIR / filename).read_bytes()
        case = read_json(first / filename)
        official_benchmark().validate_case(case)
        problem = case_from_dict(case)
        assert len(problem.graph.nodes) == 38 and len(problem.stations) == 10
        stock = sum(s.available for s in problem.stations.values())
        assert stock == sum(s.target for s in problem.stations.values())
        assert 150 <= stock <= 196
        event, = problem.events
        assert event.at_minute == 2 and len(event.edge_ids) == 2
        starting = next(iter(problem.graph.nodes))
        for node in problem.graph.nodes:
            assert problem.graph.shortest(starting, node, event.edge_ids) is not None
            assert problem.graph.shortest(node, starting, event.edge_ids) is not None


@pytest.mark.parametrize("algo", list(ALGOS))
@pytest.mark.parametrize("period", PERIODS)
def test_city_case_is_usable_by_every_solver(period, algo):
    result = run_pipeline(CASE_DIR / f"innopolis_{period}.json", algo, 0, budget=Budget(300, 30))
    assert result.status == "ok" and result.metrics["complete"]


def test_city_day_endpoint_and_catalogue():
    client = TestClient(app)
    cases = client.get("/api/cases").json()
    assert len(cases) == 1004
    assert {case["id"] for case in cases if case["source"] == "innopolis"} == {f"innopolis_{p}" for p in PERIODS}
    assert client.get("/api/cases/innopolis_evening").json()["period"] == "evening"
    response = client.get("/api/innopolis/day?algo=nearest&seed=2&objective=km&mode=live")
    assert response.status_code == 200
    result = response.json()
    assert [row["case_id"] for row in result] == [f"innopolis_{p}" for p in PERIODS]
    assert all(row["metrics"]["complete"] for row in result)


def test_day_uses_actual_stock_even_after_partial_and_marks_blocked_stages(monkeypatch):
    calls = []
    partial_stock = {}

    def fake_run(case, algo, seed, objective, mode):
        calls.append(case)
        result = RunResult(case["id"], algo, seed, objective, mode, "ok", None, {}, [], [], [], 0.0)
        if len(calls) == 1:
            partial_stock.update({s["id"]: s["available"] for s in case["stations"]})
            result.metrics = {"complete": False, "final_stock": partial_stock}
        else:
            assert {s["id"]: s["available"] for s in case["stations"]} == partial_stock
            result.status, result.metrics = "error", {"error": "simulated failure"}
        return result

    monkeypatch.setattr(day, "run_pipeline", fake_run)
    first, second, third, fourth = day.run_day("nearest", 0)
    assert len(calls) == 2 and not first.metrics["complete"]
    assert second.metrics["error"] == "simulated failure"
    assert all(result.status == "error" and "innopolis_daytime" in result.metrics["error"] for result in (third, fourth))
