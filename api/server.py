"""Stateless REST API with the version 2 benchmark as the case catalogue."""

from dataclasses import asdict
from functools import lru_cache
from json import dumps
from pathlib import Path
from re import fullmatch

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from innopolis import CASE_DIR, PERIODS
from innopolis.day import run_day
from scooters.algorithms import ALGOS
from scooters.io import benchmark_dir, case_from_dict, official_benchmark, read_json
from scooters.pipeline import RunResult, run_pipeline

from .schemas import Algorithm, CheckRequest, CompareRequest, CompareRow, Mode, Objective, RunRequest

app = FastAPI(title="AIitochka Scooter Rebalancing")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

LABELS = {"official_greedy": "Official greedy", "nearest": "Nearest",
          "hill_climber": "Hill climbing", "simulated_annealing": "Simulated annealing", "genetic": "Genetic"}
CITY_IDS = frozenset(f"innopolis_{period}" for period in PERIODS)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [f"{'.'.join(map(str, error['loc']))}: {error['msg']}" for error in exc.errors()]
    return JSONResponse({"error": "; ".join(errors)}, status_code=400)


@app.exception_handler(ValueError)
@app.exception_handler(OSError)
async def bad_request(_request: Request, exc: ValueError | OSError) -> JSONResponse:
    return JSONResponse({"error": str(exc)}, status_code=400)


def _case(case_id: str) -> dict:
    if not fullmatch(r"[A-Za-z0-9_-]+", case_id):
        raise ValueError("Invalid case ID")
    root = (CASE_DIR if case_id in CITY_IDS else benchmark_dir() / "cases").resolve()
    path = (root / f"{case_id}.json").resolve()
    if path.parent != root or not path.is_file():
        raise ValueError(f"Unknown case: {case_id}")
    return read_json(path)


@lru_cache(maxsize=2)
def _catalogue(root: Path, source: str) -> list[dict]:
    cases = []
    for path in sorted(root.glob("*.json")):
        case = read_json(path)
        cases.append({"id": case["id"], "difficulty": case["difficulty"], "period": case["period"],
                      "n_nodes": len(case["nodes"]), "n_stations": len(case["stations"]),
                      "n_trucks": len(case["trucks"]), "n_events": len(case["events"]), "source": source})
    if not cases:
        raise ValueError(f"No case JSON files in {root}")
    return cases


@app.get("/api/cases")
def list_cases() -> list[dict]:
    return _catalogue(benchmark_dir() / "cases", "benchmark") + _catalogue(CASE_DIR, "innopolis")


@app.get("/api/cases/{case_id}")
def get_case(case_id: str) -> dict:
    return _case(case_id)


@app.get("/api/algos")
def list_algorithms() -> list[dict]:
    return [{"name": name, "label": LABELS[name], "stochastic": algo.stochastic} for name, algo in ALGOS.items()]


@app.post("/api/run")
def run(request: RunRequest) -> dict:
    case = _case(request.case_id) if request.case_id is not None else request.case
    dumps(case, allow_nan=False)
    result = run_pipeline(case, request.algo, request.seed, request.objective, request.mode,
                          [event.model_dump() for event in request.user_events], routing=request.routing,
                          pathfinding=request.pathfinding)
    if result.status == "error":
        raise ValueError(result.metrics["error"])
    return asdict(result)


def _compare_row(result: RunResult) -> CompareRow:
    return CompareRow(case_id=result.case_id, algo=result.algo, seed=result.seed, objective=result.objective,
                      mode=result.mode, routing=result.routing, pathfinding=result.pathfinding,
                      status=result.status, runtime_ms=result.runtime_ms,
                      replan_count=len(result.replans), **result.metrics)


@app.post("/api/compare")
def compare(request: CompareRequest) -> list[CompareRow]:
    case = _case(request.case_id)
    events = [event.model_dump() for event in request.user_events]
    case_from_dict({**case, "events": [*case["events"], *events]}, build_task_list=False)
    return [_compare_row(run_pipeline(case, algo, seed, request.objective, request.mode, events,
                                      routing=request.routing, pathfinding=request.pathfinding))
            for algo in request.algos for seed in request.seeds]


@app.post("/api/check")
def check(request: CheckRequest) -> dict:
    try:
        metrics = official_benchmark().evaluate(_case(request.case_id), request.solution)
        dumps(metrics, allow_nan=False)
    except (TypeError, KeyError) as exc:
        raise ValueError(f"Invalid solution: {exc}") from exc
    return metrics


@app.get("/api/innopolis/day")
def innopolis_day(algo: Algorithm = "official_greedy", seed: int = 0, objective: Objective = "km",
                  mode: Mode = "known") -> list[dict]:
    return [asdict(result) for result in run_day(algo, seed, objective, mode)]
