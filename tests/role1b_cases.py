"""Case factories and official sample IDs shared by role 1B tests."""

from scooters.io import benchmark_dir, read_json

DAYTIME = [f"{level}_daytime_s{seed}" for level in ("easy", "medium", "hard")
           for seed in (11, 22, 33, 44)]
EDGE_CASES = [path.stem for path in sorted((benchmark_dir() / "reference").glob("edge_*.json"))]


def benchmark_case(case_id: str) -> dict:
    return read_json(benchmark_dir() / "cases" / f"{case_id}.json")


def road(edge_id: str, src: str, dst: str, minutes: float, km: float) -> dict:
    return {"id": edge_id, "from": src, "to": dst, "distance_km": km,
            "travel_minutes": {period: minutes for period in ("morning", "daytime", "evening", "night")}}


def station(station_id: str, node: str, available: int, target: int) -> dict:
    return {"id": station_id, "node_id": node, "available": available, "target": target}


def small_case(nodes, edges, stations, *, starts=("A", "A"), events=(), deadline=180) -> dict:
    return {"version": 2, "id": "synthetic_test", "difficulty": "edge", "period": "morning",
            "day_type": "weekday", "deadline_minutes": deadline, "synthetic": True,
            "distance_model": "weighted_graph", "nodes": [{"id": node} for node in nodes], "edges": list(edges),
            "stations": list(stations), "events": list(events),
            "trucks": [{"id": f"v{i}", "start_node_id": node, "capacity": 10, "initial_load": 0}
                       for i, node in enumerate(starts)]}
