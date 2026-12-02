"""Read and validate cases and exchange solutions with the official benchmark."""

import sys
from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import replace
from importlib.util import module_from_spec, spec_from_file_location
from json import dump, load
from os import environ
from pathlib import Path
from threading import Lock

from .graph import Graph
from .model import Closure, PathMap, Station, Stop, Truck
from .model import Plan as Plan, Problem as Problem

_BENCHMARK_LOCK = Lock()


def benchmark_dir() -> Path:
    """Locate the unchanged local benchmark independently of the working directory."""
    configured = environ.get("SCOOTERS_BENCHMARK_DIR")
    if configured:
        candidates = [Path(configured).expanduser().resolve()]
    else:
        candidates = [root / "benchmarks_v2" for root in Path(__file__).resolve().parents]
    for candidate in candidates:
        if (candidate / "benchmark.py").is_file():
            return candidate
    raise ValueError("Benchmark missing: extract benchmarks_v2/ at the project root "
                     "or set SCOOTERS_BENCHMARK_DIR")


def official_benchmark():
    """Load the local evaluator under the name used by the 1A adapter."""
    path = benchmark_dir() / "benchmark.py"
    with _BENCHMARK_LOCK:
        module = sys.modules.get("benchmark")
        if module is not None and Path(getattr(module, "__file__", "") or ".").resolve() == path:
            return module
        spec = spec_from_file_location("benchmark", path)
        if spec is None or spec.loader is None:
            raise ValueError(f"Could not load benchmark: {path}")
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules["benchmark"] = module
        return module


def read_json(path: str | Path):
    def reject_constant(value: str):
        raise ValueError(f"Invalid JSON number: {value}")

    with Path(path).open(encoding="utf-8-sig") as stream:
        return load(stream, parse_constant=reject_constant)


def save_json(obj, path: str | Path) -> None:
    with Path(path).open("w", encoding="utf-8", newline="\n") as stream:
        dump(obj, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")


def case_from_dict(case: dict, *, build_task_list: bool = True) -> Problem:
    """Validate the v2 schema and take ownership of an independent copy."""
    if not isinstance(case, dict):
        raise ValueError("Case must be a JSON object")
    data = deepcopy(case)
    try:
        for key in ("nodes", "edges", "stations", "trucks", "events"):
            if not isinstance(data[key], list) or any(not isinstance(item, dict) for item in data[key]):
                raise ValueError(f"Case {key} must be a list of objects")
        if any(not isinstance(event.get("edge_ids"), list) for event in data["events"]):
            raise ValueError("Closure edge_ids must be a list")
        official_benchmark().validate_case(data)
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError(f"Invalid benchmark case: {exc}") from exc

    stations = {s["id"]: Station(s["id"], s["node_id"], s.get("kind"), s["available"], s["target"])
                for s in data["stations"]}
    trucks = {t["id"]: Truck(t["id"], t["start_node_id"], int(t["capacity"])) for t in data["trucks"]}
    events = tuple(sorted((Closure(e["at_minute"], frozenset(e["edge_ids"])) for e in data["events"]),
                          key=lambda event: event.at_minute))
    problem = Problem(data, data["period"], data["deadline_minutes"], stations, trucks, events, Graph(data), ())
    if build_task_list:
        from .decoder import build_tasks

        problem = replace(problem, tasks=build_tasks(problem))
    return problem


def load_case(path: str | Path) -> Problem:
    return case_from_dict(read_json(path))


def from_official(solution: dict) -> Plan:
    """Convert official stops to handling actions without importing any paths."""
    return {route["truck_id"]: [Stop(stop["station_id"], stop.get("pickup", 0), stop.get("drop", 0))
                               for stop in route["stops"]]
            for route in solution["routes"]}


def to_official(plan: Plan, paths: Mapping[tuple[str, int], tuple[str, ...]],
                trucks: Iterable[str] = ()) -> dict:
    """Export explicit paths indexed by (truck ID, zero-based stop index)."""
    routes = []
    for tid in sorted(set(plan).union(trucks)):
        stops = []
        for index, stop in enumerate(plan.get(tid, ())):
            try:
                edges = paths[tid, index]
            except KeyError as exc:
                raise ValueError(f"Missing executed path for {tid}, stop {index}") from exc
            stops.append({"station_id": stop.station_id, "pickup": stop.pickup, "drop": stop.drop,
                          "edge_ids": list(edges)})
        routes.append({"truck_id": tid, "stops": stops})
    return {"routes": routes}


def submitted_paths(solution: dict) -> PathMap:
    """Read only explicitly provided legs from a validated reference solution."""
    return {(route["truck_id"], index): tuple(stop["edge_ids"])
            for route in solution["routes"] for index, stop in enumerate(route["stops"])
            if "edge_ids" in stop}
