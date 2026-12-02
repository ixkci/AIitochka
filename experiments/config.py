"""Configure repeatable experiment runs and benchmark case selection."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from random import Random

from scooters.io import benchmark_dir, read_json
from scooters.objective import OBJECTIVES as CORE_OBJECTIVES

ALGOS_DET = ["official_greedy", "nearest"]
ALGOS_STOCH = ["hill_climber", "simulated_annealing", "genetic"]
SEEDS = [0, 1, 2]
OBJECTIVES = list(CORE_OBJECTIVES)
MODES = ["known", "live"]
BUDGET_SECONDS = {"hill_climber": 3.0, "simulated_annealing": 3.0, "genetic": 5.0}
LEVELS = ["easy", "medium", "hard"]
COLORS = {
    "official_greedy": "#555555",
    "nearest": "#0072B2",
    "hill_climber": "#009E73",
    "simulated_annealing": "#D55E00",
    "genetic": "#CC79A7",
}
RESULTS_DIR = Path(__file__).resolve().parent / "results"
CSV_FIELDS = (
    "case_id", "difficulty", "period", "algo", "algo_seed", "mode", "objective",
    "status", "error", "complete", "unmet_target", "makespan_min", "distance_km",
    "vehicle_min", "reroute_count", "runtime_ms",
)


@dataclass(frozen=True, slots=True)
class Case:
    """Identify a case and its reporting metadata."""

    path: Path
    id: str
    difficulty: str
    period: str


def select_cases(subset: str, cases_dir: Path | None = None) -> list[Case]:
    """Select manifest cases or use JSON metadata from a custom case directory."""
    directory = (cases_dir or benchmark_dir() / "cases").resolve()
    if not directory.is_dir():
        raise ValueError(f"Case directory does not exist: {directory}")

    manifest = directory.parent / "manifest.json"
    if directory.name == "cases" and manifest.is_file():
        cases = [Case(directory.parent / entry["file"], entry["id"],
                      entry["difficulty"], entry["period"])
                 for entry in read_json(manifest)["cases"]]
        missing = [case.path for case in cases if not case.path.is_file()]
        if missing:
            raise ValueError(f"Manifest case is missing: {missing[0]}")
    else:
        cases = []
        for path in sorted(directory.glob("*.json")):
            try:
                data = read_json(path)
            except (ValueError, OSError):
                data = {}
            if not isinstance(data, dict):
                data = {}
            case_id, difficulty, period = (data.get(key) for key in ("id", "difficulty", "period"))
            cases.append(Case(path, case_id if isinstance(case_id, str) and case_id else path.stem,
                              difficulty if isinstance(difficulty, str) else "",
                              period if isinstance(period, str) else ""))

    duplicates = [case_id for case_id, count in Counter(case.id for case in cases).items() if count > 1]
    if duplicates:
        raise ValueError(f"Duplicate case ID: {duplicates[0]}")
    cases.sort(key=lambda case: case.id)
    if subset == "all":
        return cases
    if subset == "edge":
        return [case for case in cases if case.difficulty == "edge"]

    match = re.fullmatch(r"stratified\(([1-9][0-9]*)\)", subset)
    # ASSUMPTION: stratified(n) means n cases per level, capped by the available cases.
    if subset == "stratified300":
        count = 100
    elif match:
        count = int(match[1])
    else:
        raise ValueError(f"Unknown subset: {subset}. Use all, edge, stratified300 or stratified(n).")
    rng = Random(2026)
    samples = []
    for level in LEVELS:
        population = [case for case in cases if case.difficulty == level]
        samples.append(rng.sample(population, min(count, len(population))))
    # Interleave the levels so a small --limit retains representation from each level.
    return [sample[index] for index in range(max(map(len, samples)))
            for sample in samples if index < len(sample)]
