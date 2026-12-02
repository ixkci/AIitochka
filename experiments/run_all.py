"""Run the benchmark matrix and write one CSV row per attempted run."""

from __future__ import annotations

import argparse
import csv
import os
import sys
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from time import perf_counter

from tqdm import tqdm

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.config import (
    ALGOS_DET, ALGOS_STOCH, BUDGET_SECONDS, CSV_FIELDS, MODES, OBJECTIVES, RESULTS_DIR, SEEDS, Case, select_cases,
)
from scooters.algorithms import ALGOS
from scooters.algorithms.base import Budget
from scooters.io import from_official, official_benchmark, read_json, to_official
from scooters.pipeline import RunResult, run_pipeline

KEY_FIELDS = ("case_id", "algo", "mode", "objective", "algo_seed")


@dataclass(frozen=True, slots=True)
class Job:
    """Describe one independent solver invocation."""

    case: Case
    algo: str
    seed: int
    mode: str
    objective: str
    budget_scale: float
    details: bool = False

    def key(self) -> tuple[str, ...]:
        """Return the identity as stored in the CSV."""
        return self.case.id, self.algo, self.mode, self.objective, str(self.seed)


def _reference_greedy(case: dict, job: Job) -> RunResult:
    # ASSUMPTION: E1 uses the published greedy routing policy as its reference.
    benchmark = official_benchmark()
    started = perf_counter()
    automatic = benchmark.greedy(case)
    runtime_ms = (perf_counter() - started) * 1000
    replay = benchmark.evaluate(case, automatic)
    paths = {}
    for route in replay["routes"]:
        start = 0
        for index, visit in enumerate(route["visits"]):
            end = visit["edges_traversed"]
            paths[route["truck_id"], index] = tuple(route["edge_ids"][start:end])
            start = end
    explicit = to_official(from_official(automatic), paths, (truck["id"] for truck in case["trucks"]))
    metrics = benchmark.evaluate(case, explicit)
    return RunResult(job.case.id, job.algo, job.seed, job.objective, job.mode, "ok",
                     explicit, metrics, [], [], [], runtime_ms)


def _run_job(job: Job) -> dict:
    row = dict(zip(KEY_FIELDS, job.key(), strict=True))
    row.update(algo_seed=job.seed, difficulty=job.case.difficulty, period=job.case.period)
    output = {"row": row}
    try:
        case = read_json(job.case.path)
        if not isinstance(case, dict) or case.get("id") != job.case.id:
            raise ValueError(f"Invalid case or mismatched case ID: {job.case.path}")
        if job.algo == "official_greedy" and job.mode == "known":
            result = _reference_greedy(case, job)
        else:
            budget = Budget(time_limit_s=BUDGET_SECONDS.get(job.algo, 3.0) * job.budget_scale)
            result = run_pipeline(case, job.algo, job.seed, job.objective, job.mode, budget=budget)

        row.update(status=result.status, runtime_ms=result.runtime_ms,
                   reroute_count=len(result.replans), error=result.metrics.get("error", ""))
        if result.status == "ok":
            solution = result.solution
            if (solution is None
                    or sorted(route["truck_id"] for route in solution["routes"])
                    != sorted(truck["id"] for truck in case["trucks"])
                    or any(not isinstance(stop.get("edge_ids"), list)
                           for route in solution["routes"] for stop in route["stops"])):
                raise ValueError("Expected explicit edge_ids for each stop and a route for each truck")
            metrics = result.metrics
            row.update(complete=metrics["complete"], unmet_target=metrics["unmet_target"],
                       makespan_min=metrics["makespan_minutes"], distance_km=metrics["distance_km"],
                       vehicle_min=metrics["vehicle_minutes"])
        if job.details:
            output.update(history=result.history, evals=result.evals, replans=result.replans)
    except Exception as exc:
        row.update(status="error", error=f"{type(exc).__name__}: {exc}")
    return output


def make_jobs(cases: Iterable[Case], algos: list[str], seeds: list[int], modes: list[str],
              objective: str, budget_scale: float, *, details: bool = False) -> Iterator[Job]:
    """Give deterministic solvers one run and stochastic solvers one per seed."""
    for case in cases:
        for algo in algos:
            for mode in modes:
                for seed in seeds if ALGOS[algo].stochastic else [0]:
                    yield Job(case, algo, seed, mode, objective, budget_scale, details)


def run_jobs(jobs: list[Job], workers: int) -> Iterator[dict]:
    """Yield worker results in input order for repeatable output."""
    if workers == 1:
        yield from map(_run_job, jobs)
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            yield from pool.map(_run_job, jobs)


def read_rows(path: Path) -> list[dict[str, str]]:
    """Read the experiment table and reject malformed or duplicate keys."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != list(CSV_FIELDS):
            raise ValueError(f"Unexpected results columns in {path}")
        rows = list(reader)
    keys = set()
    for row in rows:
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"Malformed results row in {path}")
        key = tuple(row[field] for field in KEY_FIELDS)
        if key in keys:
            raise ValueError(f"Duplicate run key in {path}: {key}")
        keys.add(key)
    return rows


def main(argv: list[str] | None = None) -> int:
    """Parse experiment options and write results from the main process."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--algos", default=",".join(ALGOS_DET + ALGOS_STOCH))
    parser.add_argument("--seeds", default=",".join(map(str, SEEDS)))
    parser.add_argument("--objective", choices=OBJECTIVES, default="km")
    parser.add_argument("--mode", choices=MODES, default="known")
    parser.add_argument("--subset", default="stratified300")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--budget-scale", type=float, default=1.0)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--out", type=Path, default=RESULTS_DIR / "results.csv")
    args = parser.parse_args(argv)

    try:
        algos = list(dict.fromkeys(algo.strip() for algo in args.algos.split(",")))
        if any(algo not in ALGOS for algo in algos):
            raise ValueError(f"Unknown algorithm in {args.algos}")
        seeds = list(dict.fromkeys(int(seed) for seed in args.seeds.split(",")))
        if args.workers < 1 or (args.limit is not None and args.limit < 1):
            raise ValueError("Workers and case limit must be positive")
        if not isfinite(args.budget_scale) or args.budget_scale <= 0:
            raise ValueError("Budget scale must be finite and positive")
        cases = select_cases(args.subset, args.cases)[: args.limit]
        if not cases:
            raise ValueError("No cases match the requested subset")
        jobs = list(make_jobs(cases, algos, seeds, [args.mode], args.objective, args.budget_scale))
        resume = args.resume and args.out.is_file() and args.out.stat().st_size > 0
        skipped = 0
        if resume:
            previous = {tuple(row[field] for field in KEY_FIELDS) for row in read_rows(args.out)}
            with args.out.open("rb") as stream:
                stream.seek(-1, os.SEEK_END)
                if stream.read(1) not in (b"\n", b"\r"):
                    raise ValueError(f"The final CSV row in {args.out} has no line ending")
            total_jobs = len(jobs)
            jobs = [job for job in jobs if job.key() not in previous]
            skipped = total_jobs - len(jobs)

        args.out.parent.mkdir(parents=True, exist_ok=True)
        failures = 0
        with args.out.open("a" if resume else "w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
            if not resume:
                writer.writeheader()
                stream.flush()
            for output in tqdm(run_jobs(jobs, args.workers), total=len(jobs), desc="Benchmark runs", unit="run"):
                row = output["row"]
                writer.writerow(row)
                stream.flush()
                failures += row["status"] == "error"
        print(f"Written: {len(jobs)} | Skipped: {skipped} | Errors: {failures} | {args.out}")
    except (ValueError, OSError, csv.Error) as exc:
        parser.exit(1, f"Error: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
