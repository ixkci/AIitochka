"""Run the live replanning, convergence, and optional Innopolis experiments."""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev

from tqdm import tqdm

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.aggregate import case_means, is_complete, write_csv
from experiments.config import ALGOS_DET, ALGOS_STOCH, COLORS, CSV_FIELDS, MODES, RESULTS_DIR, SEEDS, Case, select_cases
from experiments.plots import LABELS, configure_style, plt, read_plot_data, save_figure
from experiments.run_all import make_jobs, run_jobs
from innopolis import CASE_DIR
from scooters.io import save_json


def _collect(cases: list[Case], algos: list[str], seeds: list[int], modes: list[str], workers: int) -> list[dict]:
    jobs = list(make_jobs(cases, algos, seeds, modes, "km", 1.0, details=True))
    outputs = list(tqdm(run_jobs(jobs, workers), total=len(jobs), desc="Detailed runs", unit="run"))
    errors = sum(output["row"]["status"] == "error" for output in outputs)
    print(f"Completed {len(jobs)} attempts | Errors: {errors}")
    return outputs


def live_vs_known(out: Path, cases_dir: Path | None, per_level: int, workers: int) -> None:
    """Compare the same cohort in both modes and retain an actual replan trace."""
    cases = select_cases(f"stratified({per_level})", cases_dir)
    if not cases:
        raise ValueError("E3 requires benchmark cases at a difficulty level")
    algos = ["nearest", "genetic"]
    outputs = _collect(cases, algos, SEEDS, MODES, workers)
    rows = [output["row"] for output in outputs]
    write_csv(out / "live_vs_known_runs.csv", CSV_FIELDS, rows)
    complete_known = {(row["case_id"], row["algo"], row["algo_seed"]): row for row in rows
                      if row["mode"] == "known" and is_complete(row)}
    example = next((output for output in outputs if output["row"]["mode"] == "live"
                    and is_complete(output["row"]) and output["replans"]
                    and (output["row"]["case_id"], output["row"]["algo"], output["row"]["algo_seed"]) in complete_known), None)
    if example is not None:
        live = example["row"]
        known = complete_known[live["case_id"], live["algo"], live["algo_seed"]]
        save_json({"known": known, "live": live, "replans": example["replans"]}, out / "live_replan_example.json")

    data = []
    for algo in algos:
        for mode in MODES:
            selected = [row for row in rows if row["algo"] == algo and row["mode"] == mode]
            cases_in_mode = case_means(selected)
            successful = [metrics for metrics in cases_in_mode.values() if "km" in metrics]
            reroutes = defaultdict(list)
            for row in selected:
                if is_complete(row):
                    reroutes[row["case_id"]].append(row["reroute_count"])
            data.append(dict(algo=algo, mode=mode, n_cases=len(cases_in_mode), n_complete_cases=len(successful),
                             km_mean=mean(metrics["km"] for metrics in successful) if successful else None,
                             makespan_mean=mean(metrics["makespan"] for metrics in successful) if successful else None,
                             complete_rate=mean(metrics["complete_rate"] for metrics in cases_in_mode.values()),
                             reroute_count_mean=mean(map(mean, reroutes.values())) if reroutes else None,
                             cases_with_replans=sum(any(counts) for counts in reroutes.values())))
    write_csv(out / "live_vs_known.csv", tuple(data[0]), data)
    _plot_live(out, algos, len(cases))


def _plot_live(out: Path, algos: list[str], n_cases: int) -> None:
    data = read_plot_data(out, "live_vs_known")
    fig, axes = plt.subplots(1, 2, figsize=(7.6, 4.6), layout="constrained")
    fig.suptitle(f"Known and live road closures (n={n_cases} cases)")
    for ax, metric, label in zip(axes, ("km_mean", "reroute_count_mean"),
                                 ("Mean distance (km)", "Mean replans per run (count)"), strict=True):
        for index, algo in enumerate(algos):
            entries = [entry for entry in data if entry["algo"] == algo and entry[metric]]
            ax.bar([MODES.index(entry["mode"]) + (index - 0.5) * 0.36 for entry in entries],
                   [float(entry[metric]) for entry in entries], width=0.36, label=LABELS[algo], color=COLORS[algo])
        ax.set(ylabel=label, xlabel="Planning mode", xticks=range(len(MODES)), xticklabels=[mode.title() for mode in MODES])
        ax.grid(axis="y", alpha=0.2)
        ax.set_axisbelow(True)
    handles, labels = axes[0].get_legend_handles_labels()
    if handles:
        fig.legend(handles, labels, loc="outside lower center", ncols=2, frameon=False)
    save_figure(fig, out, "live_vs_known")


def _curve(runs: list[dict]) -> list[dict]:
    end = min(run["evals"] for run in runs)
    checkpoints = sorted({0, end} | {number for run in runs for number, _ in run["history"] if number <= end})
    positions = [0] * len(runs)
    points = []
    for checkpoint in checkpoints:
        scores = []
        for index, run in enumerate(runs):
            history = run["history"]
            while positions[index] + 1 < len(history) and history[positions[index] + 1][0] <= checkpoint:
                positions[index] += 1
            start = history[0][1]
            scores.append(100 * history[positions[index]][1] / start if start else 100.0)
        points.append(dict(evaluations=checkpoint, score_pct_mean=mean(scores),
                           score_pct_std=stdev(scores) if len(scores) > 1 else 0.0, n_seeds=len(scores)))
    return points


def convergence(out: Path, cases_dir: Path | None, workers: int) -> None:
    """Plot best evaluator scores across five seeds, up to their shared budget."""
    cases = select_cases("stratified(1)", cases_dir)
    if not cases:
        raise ValueError("E6 requires benchmark cases at a difficulty level")
    outputs = _collect(cases, ALGOS_STOCH, list(range(5)), ["known"], workers)
    groups = defaultdict(list)
    for output in outputs:
        row = output["row"]
        if is_complete(row) and output.get("history"):
            groups[row["case_id"], row["algo"]].append(output)
    data = []
    for case in cases:
        for algo in ALGOS_STOCH:
            runs = groups[case.id, algo]
            if runs:
                data.extend({"case_id": case.id, "level": case.difficulty, "algo": algo, **point}
                            for point in _curve(runs))
    if not data:
        raise ValueError("No complete E6 runs with search history")
    write_csv(out / "convergence.csv", tuple(data[0]), data)
    _plot_curves(out, cases)


def _plot_curves(out: Path, cases: list[Case]) -> None:
    data = read_plot_data(out, "convergence")
    fig, axes = plt.subplots(1, len(cases), figsize=(7.8, 4.5), squeeze=False)
    fig.subplots_adjust(left=0.11, right=0.985, bottom=0.25, top=0.82, wspace=0.33)
    fig.suptitle(f"Search convergence (n={len(cases)} cases)", y=0.97)
    fig.supxlabel("Cost evaluations (count)", y=0.12)
    fig.supylabel("Best evaluator score (% of initial)", x=0.015)
    for ax, case in zip(axes[0], cases, strict=True):
        ax.set_title(case.difficulty.title())
        ax.grid(alpha=0.2)
        for algo in ALGOS_STOCH:
            points = [point for point in data if point["case_id"] == case.id and point["algo"] == algo]
            if not points:
                continue
            x = [int(point["evaluations"]) for point in points]
            y = [float(point["score_pct_mean"]) for point in points]
            spread = [float(point["score_pct_std"]) for point in points]
            ax.step(x, y, where="post", color=COLORS[algo], label=LABELS[algo])
            ax.fill_between(x, [value - std for value, std in zip(y, spread, strict=True)],
                            [value + std for value, std in zip(y, spread, strict=True)],
                            step="post", color=COLORS[algo], alpha=0.14)
    handles = {label: handle for ax in axes[0]
               for handle, label in zip(*ax.get_legend_handles_labels(), strict=True)}
    fig.legend(handles.values(), handles.keys(), loc="lower center", ncols=3, frameon=False)
    save_figure(fig, out, "convergence")


def innopolis(out: Path, workers: int) -> None:
    """Run the four standalone Innopolis periods as a bonus comparison."""
    cases = select_cases("all", CASE_DIR)
    outputs = _collect(cases, ALGOS_DET + ALGOS_STOCH, list(range(5)), ["known"], workers)
    write_csv(out / "innopolis_runs.csv", CSV_FIELDS, [output["row"] for output in outputs])


def main(argv: list[str] | None = None) -> int:
    """Run selected detailed experiments in priority order."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", action="append", choices=("E3", "E6", "E5"))
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--out-dir", type=Path, default=RESULTS_DIR / "detailed")
    parser.add_argument("--per-level", type=int, default=40, help="E3 cases per difficulty level")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    if args.per_level < 1 or args.workers < 1:
        parser.error("Workers and cases per level must be positive")
    configure_style()
    selected = args.experiment or ["E3", "E6"]
    try:
        if "E3" in selected:
            live_vs_known(args.out_dir, args.cases, args.per_level, args.workers)
        if "E6" in selected:
            convergence(args.out_dir, args.cases, args.workers)
        if "E5" in selected:
            innopolis(args.out_dir, args.workers)
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(1, f"Error: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
