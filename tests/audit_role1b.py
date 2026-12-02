"""Reproduce the expanded role 1B acceptance audit outside the fast test suite."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from hashlib import sha256
from math import isclose
from pathlib import Path
from random import Random
from time import perf_counter

from scooters.algorithms import ALGOS
from scooters.algorithms.base import Budget
from scooters.io import benchmark_dir, official_benchmark, read_json, save_json
from scooters.pipeline import run_pipeline


def official_control(root, entries, benchmark):
    with (root / "results/baseline.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    greedy = {row["case_id"]: row for row in rows if row["method"] == "greedy"}
    case_counts = Counter()
    failures = []
    for entry in entries:
        path = root / entry["file"]
        case_id = entry["id"]
        if sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            failures.append({"case_id": case_id, "error": "Manifest hash mismatch"})
            continue
        data = read_json(path)
        case_counts[data["difficulty"]] += 1
        official = benchmark.evaluate(data, benchmark.greedy(data))
        row = greedy[case_id]
        if not (official["complete"] and row["complete"] == "True"
                and all(isclose(official[key], float(row[key]), abs_tol=0.02, rel_tol=0)
                        for key in ("distance_km", "makespan_minutes", "vehicle_minutes"))):
            failures.append({"case_id": case_id, "error": "Automatic greedy differs from baseline"})
    return {"cases": dict(case_counts), "baseline_rows": len(rows), "checked": len(entries), "failures": failures}


def select_sample(entries, per_level):
    groups = defaultdict(list)
    for entry in entries:
        if entry["difficulty"] != "edge":
            groups[entry["difficulty"], entry["period"]].append(entry)
    rng = Random(2026)
    rng_sample = []
    for key in sorted(groups):
        rng_sample.extend(rng.sample(sorted(groups[key], key=lambda case: case["id"]), per_level // 4))
    return rng_sample


def explicit_control(root, entries, seeds, budget):
    passed = Counter()
    failures = []
    wall_max_ms = defaultdict(float)
    for entry in entries:
        data = read_json(root / entry["file"])
        case_id = data["id"]
        for algo in ALGOS:
            for seed in seeds:
                start = perf_counter()
                result = run_pipeline(data, algo, seed, "km", "known", budget=budget)
                wall_max_ms[algo] = max(wall_max_ms[algo], (perf_counter() - start) * 1000)
                if result.status == "ok" and result.metrics["complete"]:
                    passed[algo] += 1
                else:
                    failures.append({"case_id": case_id, "algo": algo, "seed": seed, "status": result.status,
                                     "unmet_target": result.metrics.get("unmet_target"),
                                     "error": result.metrics.get("error")})
    return {"mode": "known", "objective": "km", "case_ids": [entry["id"] for entry in entries],
            "seeds": seeds, "max_evals": budget.max_evals, "time_limit_s": budget.time_limit_s,
            "runs": len(entries) * len(ALGOS) * len(seeds), "complete_by_algorithm": dict(passed),
            "wall_max_ms": dict(wall_max_ms), "failures": failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-level", type=int, default=100)
    parser.add_argument("--seeds", type=int, nargs="+", default=[0])
    parser.add_argument("--max-evals", type=int, default=150)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not 4 <= args.per_level <= 328 or args.per_level % 4:
        parser.error("--per-level must be a multiple of 4 from 4 to 328")
    root = benchmark_dir()
    entries = read_json(root / "manifest.json")["cases"]
    official = official_control(root, entries, official_benchmark())
    print(f"Official automatic control: {official['checked']} cases, {len(official['failures'])} failures", flush=True)
    explicit = explicit_control(root, select_sample(entries, args.per_level), args.seeds, Budget(args.max_evals, 30))
    save_json({"automatic": official, "explicit": explicit}, args.out)
    print(json.dumps({key: value for key, value in explicit.items() if key != "case_ids"}, indent=2))
    return bool(official["failures"] or explicit["failures"])


if __name__ == "__main__":
    raise SystemExit(main())
