"""Command-line solve, independent check and batch CSV export."""

import argparse
import csv
import json
import sys
from pathlib import Path

from .algorithms import ALGOS
from .decoder import MODES
from .io import official_benchmark, read_json, save_json
from .objective import OBJECTIVES
from .pipeline import RunResult, run_pipeline
from .routing import PATHFINDING_METHODS, ROUTING_POLICIES

CSV_FIELDS = ("case_id", "difficulty", "period", "algo", "mode", "objective", "algo_seed", "status",
              "complete", "unmet_target", "target_coverage", "makespan_min", "distance_km", "vehicle_min",
              "reroute_count", "runtime_ms", "error")


def _options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--objective", choices=OBJECTIVES, default="km")
    parser.add_argument("--mode", choices=MODES, default="known")


def _csv_row(result: RunResult, case: dict) -> dict:
    row = {field: result.metrics.get(field) for field in CSV_FIELDS}
    row.update(case_id=result.case_id, difficulty=case.get("difficulty"), period=case.get("period"),
               algo=result.algo, mode=result.mode, objective=result.objective, algo_seed=result.seed,
               status=result.status, makespan_min=result.metrics.get("makespan_minutes"),
               vehicle_min=result.metrics.get("vehicle_minutes"), runtime_ms=result.runtime_ms)
    return row


def _batch(args: argparse.Namespace) -> None:
    algorithms = args.algos.split(",")
    if any(algo not in ALGOS for algo in algorithms):
        raise ValueError(f"Unknown algorithm in {args.algos}")
    seeds = [int(value) for value in args.seeds.split(",")]
    files = sorted(args.cases.glob("*.json"))
    if not files:
        raise ValueError(f"No case JSON files in {args.cases}")
    failures = 0
    with args.out.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for path in files:
            try:
                data = read_json(path)
                if not isinstance(data, dict):
                    raise ValueError("Case must be a JSON object")
            except (ValueError, OSError) as exc:
                data = None
                error = str(exc)
            for algo in algorithms:
                for seed in seeds:
                    if data is None:
                        result = RunResult(path.stem, algo, seed, args.objective, args.mode, "error", None,
                                           {"error": error}, [], [], [], 0.0)
                    else:
                        result = run_pipeline(data, algo, seed, args.objective, args.mode)
                    failures += result.status == "error"
                    writer.writerow(_csv_row(result, data or {}))
    print(f"Wrote {len(files) * len(algorithms) * len(seeds)} rows ({failures} errors) to {args.out}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    solve = commands.add_parser("solve")
    solve.add_argument("case", type=Path)
    solve.add_argument("--algo", choices=ALGOS, default="official_greedy")
    solve.add_argument("--seed", type=int, default=0)
    solve.add_argument("--out", type=Path, required=True)
    solve.add_argument("--routing", choices=ROUTING_POLICIES, default="auto")
    solve.add_argument("--pathfinding", choices=PATHFINDING_METHODS, default="astar")
    _options(solve)
    check = commands.add_parser("check")
    check.add_argument("case", type=Path)
    check.add_argument("solution", type=Path)
    batch = commands.add_parser("batch")
    batch.add_argument("--cases", type=Path, required=True)
    batch.add_argument("--algos", default=",".join(ALGOS))
    batch.add_argument("--seeds", default="0")
    batch.add_argument("--out", type=Path, required=True)
    _options(batch)
    args = parser.parse_args(argv)
    try:
        if args.command == "solve":
            result = run_pipeline(args.case, args.algo, args.seed, args.objective, args.mode,
                                  routing=args.routing, pathfinding=args.pathfinding)
            if result.solution is None:
                raise ValueError(result.metrics["error"])
            save_json(result.solution, args.out)
            summary = {key: value for key, value in result.metrics.items() if key != "routes"}
            summary["pathfinding"] = result.pathfinding
            print(json.dumps(summary, ensure_ascii=False, allow_nan=False))
        elif args.command == "check":
            metrics = official_benchmark().evaluate(read_json(args.case), read_json(args.solution))
            print(json.dumps(metrics, ensure_ascii=False, allow_nan=False))
        else:
            _batch(args)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
