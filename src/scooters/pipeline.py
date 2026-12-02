"""Solve, simulate and independently verify one redistribution run."""

from dataclasses import dataclass, replace
from json import dumps
from math import isclose, isfinite
from pathlib import Path
from random import Random
from time import perf_counter

from .algorithms import ALGOS
from .algorithms.base import Budget
from .decoder import MODES, Decoder
from .io import case_from_dict, official_benchmark, read_json, to_official
from .objective import OBJECTIVES
from .routing import resolve_routing
from .simulate import simulate, timeline_from_routes


@dataclass(slots=True)
class RunResult:
    case_id: str
    algo: str
    seed: int
    objective: str
    mode: str
    status: str
    solution: dict | None
    metrics: dict
    timeline: list[dict]
    replans: list[dict]
    history: list[tuple[int, float]]
    runtime_ms: float
    evals: int = 0
    routing: str = "fastest"
    pathfinding: str = "dijkstra"


def _verify(simulated: dict, official: dict) -> None:
    for key in ("complete", "unmet_target", "target_coverage", "final_stock"):
        if simulated[key] != official[key]:
            raise ValueError(f"Independent replay differs on {key}")
    for key in ("makespan_minutes", "distance_km", "vehicle_minutes"):
        if not isclose(simulated[key], official[key], rel_tol=0, abs_tol=0.02):
            raise ValueError(f"Independent replay differs on {key}")
    for expected, checked in zip(simulated["routes"], official["routes"], strict=True):
        for key in ("truck_id", "load", "edge_ids", "traversals", "visits", "unserved_stops"):
            if expected[key] != checked[key]:
                raise ValueError(f"Independent replay differs on {key} for {expected['truck_id']}")


def run_pipeline(case: dict | str | Path, algo: str, seed: int, objective: str = "km",
                 mode: str = "known", user_events: list[dict] | None = None,
                 budget: Budget | None = None, *, routing: str = "auto", pathfinding: str = "astar") -> RunResult:
    """Use a common explicit replay for all algorithms and retain live P0 decisions."""
    case_id = Path(case).stem if isinstance(case, (Path, str)) else "custom"
    if isinstance(case, dict) and isinstance(case.get("id"), str):
        case_id = case["id"]
    result = RunResult(case_id, algo, seed, objective, mode, "error", None, {}, [], [], [], 0.0, routing=routing)
    try:
        if algo not in ALGOS or objective not in OBJECTIVES or mode not in MODES:
            raise ValueError(f"Unknown algorithm, objective or mode: {algo}, {objective}, {mode}")
        result.routing = resolve_routing(routing, objective)
        if type(seed) is not int:
            raise ValueError("Seed must be an integer")
        data = read_json(case) if isinstance(case, (Path, str)) else case
        if not isinstance(data, dict):
            raise ValueError("Case must be a JSON object")
        if user_events is not None:
            if not isinstance(user_events, list) or not isinstance(data.get("events"), list):
                raise ValueError("Events must be lists of closure objects")
            data = {**data, "events": [*data["events"], *user_events]}
        problem = case_from_dict(data, build_task_list=False)
        if isinstance(problem.case.get("id"), str):
            result.case_id = problem.case["id"]
        decoder = Decoder(problem, objective, mode, routing=result.routing, pathfinding=pathfinding,
                          prepare_tasks=algo not in ("nearest", "official_greedy"))
        result.pathfinding = decoder.router.pathfinding
        if budget is None:
            budget = Budget(time_limit_s=5.0 if algo == "genetic" else 3.0)
        if (type(budget.max_evals) is not int or budget.max_evals < 0
                or not isfinite(budget.time_limit_s) or budget.time_limit_s < 0):
            raise ValueError("Budget limits must be finite and nonnegative")
        started = perf_counter()
        variants = [decoder.problem]
        if decoder.by_distance and algo == "nearest":
            variants.append(replace(decoder.problem, planning_distance=True))
        solutions = []
        failures = []
        try:
            for variant in variants:
                try:
                    solutions.append(ALGOS[algo].solve(variant, decoder, Random(seed), budget))
                except ValueError as exc:
                    failures.append(exc)
        finally:
            result.runtime_ms = (perf_counter() - started) * 1000
        if not solutions:
            raise failures[0]
        solved = solutions[0]
        result.history = [(iteration, float(cost)) for iteration, cost in solved.history]
        result.evals = solved.evals
        if solved.plan is not None:
            plan = solved.plan
        elif solved.order is not None:
            plan = decoder.decode(solved.order)
        else:
            raise ValueError("Solver returned neither a plan nor an order")
        closed = decoder.problem.planning_closed
        router = decoder.router
        planned = router.plan_paths(problem, plan, closed, by_distance=decoder.by_distance)
        if len(solutions) > 1 and (alternative := solutions[1].plan) is not None:
            # Compare nearest's two stop plans using only the roads known at planning time.
            alternate_paths = router.plan_paths(problem, alternative, closed)
            if alternate_paths is not None and (planned is None or router.totals(alternate_paths) < router.totals(planned)):
                plan, planned = alternative, alternate_paths
        sim = simulate(problem, plan, mode, initial_paths=planned, router=router, by_distance=decoder.by_distance)
        result.replans = sim.replans
        unserved = [route["truck_id"] for route in sim.metrics["routes"] if route["unserved_stops"]]
        if unserved:
            raise ValueError(f"Unreachable scheduled stops for {', '.join(unserved)}")
        solution = to_official(plan, sim.paths, problem.trucks)
        metrics = official_benchmark().evaluate(problem.case, solution)
        _verify(sim.metrics, metrics)
        timeline = timeline_from_routes(metrics["routes"])
        dumps((metrics, timeline, result.history, result.replans), allow_nan=False)
        result.solution, result.metrics, result.timeline, result.status = solution, metrics, timeline, "ok"
    except (ValueError, OSError) as exc:
        result.metrics = {"error": str(exc)}
    return result
