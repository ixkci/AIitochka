"""Exercise the web contract over ASGI, including a real user closure."""

import json

import pytest
from fastapi.testclient import TestClient

from api.server import app
from role1b_cases import benchmark_case, road, small_case, station
from scooters.algorithms import ALGOS
from scooters.io import official_benchmark

client = TestClient(app)


def test_catalogue_registry_and_cors():
    cases = client.get("/api/cases").json()
    official = [case for case in cases if case["source"] == "benchmark"]
    assert len(official) == 1000 and len({case["id"] for case in cases}) == len(cases)
    assert sum(case["difficulty"] == "edge" for case in official) == 9
    assert client.get("/api/cases/edge_single_transfer").json() == benchmark_case("edge_single_transfer")
    algos = client.get("/api/algos").json()
    assert {algo["name"]: algo["stochastic"] for algo in algos} == {name: solver.stochastic
                                                                  for name, solver in ALGOS.items()}
    preflight = client.options("/api/run", headers={"Origin": "http://localhost:5173",
                                                    "Access-Control-Request-Method": "POST",
                                                    "Access-Control-Request-Headers": "Content-Type"})
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_live_endpoint_exports_explicit_path_timeline_and_replans():
    case = benchmark_case("edge_closure_detour")
    events, case["events"] = case["events"], []
    request = {"case": case, "algo": "official_greedy", "mode": "live"}
    initial = client.post("/api/run", json=request).json()
    assert initial["solution"]["routes"][0]["stops"][1]["edge_ids"] == ["A_X", "X_D"]
    response = client.post("/api/run", json={**request, "user_events": events})
    assert response.status_code == 200
    actual = response.json()
    assert actual["status"] == "ok" and actual["objective"] == "km"
    assert actual["replans"][0]["old_path"] == ["X_D"]
    assert actual["replans"][0]["new_path"] == ["X_C", "C_D"]
    assert actual["replans"][0]["event_at"] == 1 and actual["replans"][0]["t"] == 2
    assert actual["metrics"] == official_benchmark().evaluate({**case, "events": events}, actual["solution"])
    assert actual["metrics"]["reroute_count"] == 0
    trace = [t for t in actual["timeline"] if t["truck_id"] == "v0"]
    assert trace[0]["load_after"] == 6 and trace[-1]["load_after"] == 0
    assert [t["edge_id"] for t in trace if t["type"] == "edge"] == ["A_X", "X_C", "C_D"]
    json.dumps(actual, allow_nan=False)


def test_compare_rows_and_check_endpoint():
    case_id = "edge_single_transfer"
    request = {"case_id": case_id, "algos": ["official_greedy", "genetic"], "seeds": [0, 7]}
    response = client.post("/api/compare", json=request)
    assert response.status_code == 200
    rows = response.json()
    assert [(row["algo"], row["seed"]) for row in rows] == [(a, s) for a in request["algos"] for s in request["seeds"]]
    assert all(row["complete"] and row["distance_km"] > 0 and "timeline" not in row for row in rows)
    run = client.post("/api/run", json={"case_id": case_id}).json()
    check = client.post("/api/check", json={"case_id": case_id, "solution": run["solution"]})
    assert check.status_code == 200 and check.json() == run["metrics"]


def test_auto_distance_routing_in_api():
    case = small_case("ABD", [road("ad", "A", "D", 4, 6), road("ab", "A", "B", 5, 2),
                             road("bd", "B", "D", 5, 2)],
                      [station("a", "A", 10, 0), station("d", "D", 140, 150)])
    response = client.post("/api/run", json={"case": case})
    assert response.status_code == 200
    run = response.json()
    assert run["routing"] == "distance" and run["metrics"]["complete"] and run["metrics"]["distance_km"] == 4
    compare = client.post("/api/compare", json={"case_id": "edge_single_transfer", "routing": "distance",
                                                "algos": ["nearest", "genetic"]})
    assert compare.status_code == 200
    assert all(row["routing"] == "distance" and row["complete"] for row in compare.json())
    live = client.post("/api/run", json={"case": case, "routing": "distance", "mode": "live"})
    assert live.status_code == 200 and live.json()["metrics"]["distance_km"] == 4
    rejected = client.post("/api/run", json={"case": case, "routing": "distance", "objective": "makespan"})
    assert rejected.status_code == 400 and "objective=km" in rejected.json()["error"]


def test_api_accepts_a_pathfinder_and_reports_the_effective_method():
    request = {"case_id": "easy_daytime_s11", "algo": "nearest"}
    astar = client.post("/api/run", json=request).json()
    dijkstra = client.post("/api/run", json={**request, "pathfinding": "dijkstra"}).json()
    assert astar["pathfinding"] == "astar" and dijkstra["pathfinding"] == "dijkstra"
    assert astar["solution"] == dijkstra["solution"] and astar["metrics"] == dijkstra["metrics"]
    fallback = client.post("/api/run", json={"case_id": "edge_single_transfer"}).json()
    assert fallback["pathfinding"] == "dijkstra" and fallback["metrics"]["complete"]


@pytest.mark.parametrize("body", [
    {}, {"case": {}, "case_id": "edge_balanced"}, {"case_id": "missing"},
    {"case_id": "../manifest"}, {"case_id": ".\\edge_balanced"}, {"case": {"version": 2}},
    {"case_id": "edge_balanced", "seed": True}, {"case_id": "edge_balanced", "seed": "1"},
    {"case_id": "edge_balanced", "mode": "automatic"}, {"case_id": "edge_balanced", "objective": "vehicle_min"},
    {"case_id": "edge_balanced", "user_events": [{"at_minute": 1, "edge_ids": ["missing"]}]},
])
def test_bad_requests_use_shared_error_contract(body):
    response = client.post("/api/run", json=body)
    assert response.status_code == 400 and set(response.json()) == {"error"}


@pytest.mark.parametrize("content", ['{"case":{"custom_weight":1e309}}',
                                     '{"case_id":"edge_balanced","user_events":['
                                     '{"at_minute":NaN,"edge_ids":["road"]}]}', '{broken'])
def test_nonfinite_or_malformed_json_is_rejected(content):
    response = client.post("/api/run", content=content, headers={"Content-Type": "application/json"})
    assert response.status_code == 400 and set(response.json()) == {"error"}
