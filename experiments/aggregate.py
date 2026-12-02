"""Verify and summarize one condition from the experiment CSV."""

from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from datetime import date
from math import isclose
from pathlib import Path
from statistics import mean, median, stdev

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.config import ALGOS_DET, ALGOS_STOCH, LEVELS, MODES, OBJECTIVES, RESULTS_DIR
from experiments.run_all import read_rows
from scooters.io import benchmark_dir, read_json, save_json

SUMMARY_FIELDS = ("km_mean", "makespan_mean", "runtime_ms_mean", "complete_rate", "km_gain_pct_mean")
SCORED_COLUMNS = {
    "km": "distance_km", "makespan": "makespan_min", "vehicle_min": "vehicle_min", "runtime_ms": "runtime_ms",
}


def is_complete(row: dict) -> bool:
    """Identify a successfully verified full solution."""
    return row["status"] == "ok" and str(row["complete"]).lower() == "true"


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict]) -> None:
    """Write raw numeric precision with a fixed column order."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def verify_baseline(rows: list[dict], path: Path) -> int:
    """Require official reference rows to match v2 greedy within 0.02 km or min."""
    greedy = [row for row in rows if row["algo"] == "official_greedy" and row["mode"] == "known"]
    if not greedy:
        return 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reference = {row["case_id"]: row for row in csv.DictReader(stream) if row["method"] == "greedy"}
    for row in greedy:
        case_id = row["case_id"]
        expected = reference.get(case_id)
        if expected is None:
            raise ValueError(f"Baseline has no greedy row for {case_id}")
        if (row["status"] != "ok" or expected["status"] != "ok"
                or is_complete(row) != is_complete(expected) or row["unmet_target"] != expected["unmet_target"]):
            raise ValueError(f"Baseline mismatch for {case_id}: status, complete or unmet_target")
        columns = {"distance_km": "distance_km", "makespan_min": "makespan_minutes",
                   "vehicle_min": "vehicle_minutes"}
        for actual, published in columns.items():
            if not isclose(float(row[actual]), float(expected[published]), rel_tol=0, abs_tol=0.02 + 1e-12):
                raise ValueError(f"Baseline mismatch for {case_id} on {actual}: {row[actual]} vs {expected[published]}")
    return len(greedy)


def case_means(rows: list[dict]) -> dict[tuple[str, str, str], dict]:
    """Average successful seeds and the completion indicator within each case."""
    groups = defaultdict(list)
    for row in rows:
        groups[row["difficulty"], row["algo"], row["case_id"]].append(row)

    averages = {}
    for key, runs in groups.items():
        successful = [row for row in runs if is_complete(row)]
        averages[key] = {"complete_rate": len(successful) / len(runs)}
        if successful:
            averages[key].update({metric: mean(float(row[column]) for row in successful)
                                  for metric, column in SCORED_COLUMNS.items()})
    return averages


def summarize(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Aggregate case means, with relative gains computed on matched cases."""
    cases = case_means(rows)
    groups = defaultdict(dict)
    for (level, algo, case_id), metrics in cases.items():
        groups[level, algo][case_id] = metrics
    summaries, comparisons = [], []
    for (level, algo), group in groups.items():
        successful = [metrics for metrics in group.values() if "km" in metrics]
        km = [metrics["km"] for metrics in successful]
        makespan = [metrics["makespan"] for metrics in successful]
        runtimes = sorted(metrics["runtime_ms"] for metrics in successful)
        ref = groups.get((level, "official_greedy"), {})
        gains = {metric: [(ref[case_id][metric] - metrics[metric]) / ref[case_id][metric] * 100
                          for case_id, metrics in group.items()
                          if metric in metrics and ref.get(case_id, {}).get(metric)]
                 for metric in ("km", "makespan")}
        completion = mean(metrics["complete_rate"] for metrics in group.values())
        p95 = None
        if runtimes:
            index = 0.95 * (len(runtimes) - 1)
            left = int(index)
            p95 = runtimes[left] + (index - left) * (runtimes[min(left + 1, len(runtimes) - 1)] - runtimes[left])
        summaries.append(dict(level=level, algo=algo, n_cases=len(group), km_mean=mean(km) if km else None,
                              km_median=median(km) if km else None, km_std=stdev(km) if len(km) > 1 else None,
                              makespan_mean=mean(makespan) if makespan else None,
                              makespan_median=median(makespan) if makespan else None,
                              vehicle_min_mean=mean(metrics["vehicle_min"] for metrics in successful) if successful else None,
                              runtime_ms_mean=mean(runtimes) if runtimes else None, runtime_ms_p95=p95,
                              complete_rate=completion, failure_rate=1 - completion))
        comparisons.append(dict(level=level, algo=algo, n_pairs=len(gains["km"]),
                                km_gain_pct_mean=mean(gains["km"]) if gains["km"] else None,
                                km_gain_pct_median=median(gains["km"]) if gains["km"] else None,
                                makespan_gain_pct_mean=mean(gains["makespan"]) if gains["makespan"] else None))
    order = {key: index for index, key in enumerate(LEVELS + ["edge"] + ALGOS_DET + ALGOS_STOCH)}
    for table in (summaries, comparisons):
        table.sort(key=lambda row: (order.get(row["level"], 99), row["level"], order.get(row["algo"], 99), row["algo"]))
    return summaries, comparisons


def _format(value: float | None, suffix: str = "") -> str:
    return "—" if value is None else f"{value:.2f}{suffix}"


def _write_reports(out: Path, checked: int, command: str) -> None:
    summary = read_json(out / "summary.json")
    conditions = summary["conditions"]
    n_cases = conditions["n_cases"]
    context = (f"{n_cases} cases from `{conditions['subset']}` with objective `{conditions['objective']}` "
               f"and mode `{conditions['mode']}`. Stochastic seeds {conditions['seeds']}.")
    table = ["| Level | Algorithm | Distance (km) | Makespan (min) | Runtime (ms) | Complete | Km gain |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for level, algorithms in summary["by_level"].items():
        for algo, row in algorithms.items():
            table.append(f"| {level} | `{algo}` | {_format(row['km_mean'])} | "
                         f"{_format(row['makespan_mean'])} | {_format(row['runtime_ms_mean'])} | "
                         f"{_format(row['complete_rate'] * 100, '%')} | {_format(row['km_gain_pct_mean'], '%')} |")
    body = "\n".join(table)
    baseline_note = ""
    if checked:
        baseline_note = (f"Validated {checked} reference rows against `baseline.csv` with a tolerance of 0.02. "
                         "The reference reconstructs the published greedy paths and verifies them with explicit `edge_ids`. "
                         "Its road closures take effect at the published event times. The other E1 solvers plan around all "
                         "known road closures from the start. Greedy is a heuristic baseline.\n\n")
    (out / "RESULTS.md").write_text(
        f"# Benchmark results\n\n{context} Run date {conditions['date']}.\n\n{body}\n\n"
        "Distance, makespan and runtime use verified complete solutions. Seeds are averaged within a case "
        "before averaging across cases. Completion gives each case equal weight. "
        "Distance gain is paired with greedy on the same case and skips zero reference distance.\n\n"
        f"{baseline_note}"
        "`summary_by_level.csv` includes vehicle-minutes. The default solver budget is 5,000 evaluations "
        "with time limits of 3 seconds for hill climbing and simulated annealing and 5 seconds for the genetic "
        "algorithm. Runtime measures the solver call.\n\n"
        "## Reproduce\n\nUse Python 3.11+ and extract the shared `benchmarks_v2` archive at the repository root.\n\n"
        f"```sh\npython -m pip install -e \".[experiments]\"\n{command}\n```\n\n"
        "Run `make experiments-small` for a six-case check and `make experiments-small "
        "EXPERIMENTS_SMALL_ARGS=--resume` to confirm that it skips existing rows.\n\n"
        "Run `python -m experiments.detailed` for E3 and E6. The E3 `reroute_count` counts replans from the runtime "
        "trace. E6 plots the best evaluator score relative to the initial score, with a one-standard-deviation "
        "band across seeds. Use `python -m experiments.detailed --experiment E5` for the optional Innopolis "
        "period comparison.\n", encoding="utf-8",
    )
    (out / "slide_benchmark.md").write_text(
        f"# E1 · Scooter redistribution benchmark\n\n{context}\n\n"
        "Use [summary.json](summary.json) as the sole source for numbers in the presentation. "
        "The table below and the three E1 plots are generated from its metrics.\n\n"
        f"{body}\n\n"
        "Distance is the primary metric. Makespan is the finish time of the last van. "
        "Km gain is relative to published greedy on the same cases.\n", encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    """Validate raw results and generate CSV, JSON and Markdown reports."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=RESULTS_DIR / "results.csv")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--out-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--subset", default="stratified300")
    parser.add_argument("--mode", choices=MODES)
    parser.add_argument("--objective", choices=OBJECTIVES)
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    args = parser.parse_args(argv)
    try:
        rows = [row for row in read_rows(args.input)
                if (args.mode is None or row["mode"] == args.mode)
                and (args.objective is None or row["objective"] == args.objective)]
        matrix = {(row["mode"], row["objective"]) for row in rows}
        if len(matrix) != 1:
            raise ValueError("Select one nonempty mode and objective with --mode and --objective")
        mode, objective = matrix.pop()
        checked = 0
        if mode == "known" and any(row["algo"] == "official_greedy" for row in rows):
            checked = verify_baseline(rows, args.baseline or benchmark_dir() / "results" / "baseline.csv")
        summaries, comparisons = summarize(rows)
        conditions = {"n_cases": len({row["case_id"] for row in rows}), "subset": args.subset,
                      "seeds": sorted({int(row["algo_seed"]) for row in rows if row["algo"] in ALGOS_STOCH}),
                      "mode": mode, "objective": objective, "date": args.date.isoformat()}
        out = args.out_dir
        write_csv(out / "summary_by_level.csv", tuple(summaries[0]), summaries)
        write_csv(out / "vs_baseline.csv", tuple(comparisons[0]), comparisons)
        by_level = {level: {} for level in LEVELS}
        combined = [{**row, **gain} for row, gain in zip(summaries, comparisons, strict=True)]
        for row in combined:
            by_level.setdefault(row["level"], {})[row["algo"]] = {key: row[key] for key in SUMMARY_FIELDS}
        save_json({"conditions": conditions, "by_level": by_level}, out / "summary.json")
        algos = ",".join(algo for algo in ALGOS_DET + ALGOS_STOCH if any(row["algo"] == algo for row in rows))
        seeds = ",".join(map(str, conditions["seeds"])) or "0"
        command = (f'python -m experiments.run_all --subset "{args.subset}" --limit {conditions["n_cases"]} '
                   f"--mode {mode} --objective {objective} --algos {algos} --seeds {seeds}\n"
                   f'python -m experiments.aggregate --subset "{args.subset}"\npython -m experiments.plots')
        _write_reports(out, checked, command)
        print(f"Summarized {len(rows)} rows | Baseline rows checked: {checked} | {out}")
    except (ValueError, OSError, KeyError, csv.Error) as exc:
        parser.exit(1, f"Error: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
