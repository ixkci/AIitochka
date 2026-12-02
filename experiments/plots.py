"""Plot the three headline benchmark comparisons and export their source data."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.aggregate import write_csv
from experiments.config import ALGOS_DET, ALGOS_STOCH, COLORS, LEVELS, RESULTS_DIR
from scooters.io import read_json

LABELS = {
    "official_greedy": "Official greedy",
    "nearest": "Nearest",
    "hill_climber": "Hill climber",
    "simulated_annealing": "Simulated annealing",
    "genetic": "Genetic",
}


def configure_style() -> None:
    """Set a consistent font and output resolution for a presentation."""
    plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False,
                         "figure.dpi": 150, "savefig.dpi": 150})


def save_figure(figure: plt.Figure, out: Path, name: str) -> None:
    """Write a PNG and release the figure."""
    out.mkdir(parents=True, exist_ok=True)
    figure.savefig(out / f"{name}.png", dpi=150)
    plt.close(figure)


def read_plot_data(out: Path, name: str) -> list[dict[str, str]]:
    """Read the data from the CSV next to the corresponding figure."""
    with (out / f"{name}.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _export_plot_data(out: Path, name: str, metrics: tuple[str, ...], rows: list[dict]) -> None:
    fields = ("level", "algo", *metrics)
    write_csv(out / f"{name}.csv", fields, [{key: row[key] for key in fields} for row in rows])


def _bars(rows: list[dict], levels: list[str], algos: list[str], n: int, out: Path, metric: str,
          name: str, title: str, ylabel: str) -> None:
    _export_plot_data(out, name, (metric,), [row for row in rows if row[metric] is not None])
    data = read_plot_data(out, name)
    fig, ax = plt.subplots(figsize=(7.6, 4.5), layout="constrained")
    width = 0.8 / len(algos)
    for index, algo in enumerate(algos):
        entries = [row for row in data if row["algo"] == algo]
        if entries:
            offset = (index - (len(algos) - 1) / 2) * width
            ax.bar([levels.index(row["level"]) + offset for row in entries], [float(row[metric]) for row in entries],
                   width=width, label=LABELS[algo], color=COLORS[algo])
    ax.set(title=f"{title} (n={n} cases)", xlabel="Difficulty level", ylabel=ylabel,
           xticks=range(len(levels)), xticklabels=[level.title() for level in levels])
    if data:
        ax.legend(ncols=3, loc="upper center", bbox_to_anchor=(0.5, -0.2), frameon=False)
    ax.grid(axis="y", alpha=0.2)
    ax.set_axisbelow(True)
    save_figure(fig, out, name)


def _scatter(rows: list[dict], levels: list[str], algos: list[str], n: int, out: Path) -> None:
    from matplotlib.lines import Line2D

    name = "runtime_vs_quality"
    selected = [row for row in rows if row["runtime_ms_mean"] is not None and row["runtime_ms_mean"] > 0
                and row["km_mean"] is not None]
    _export_plot_data(out, name, ("runtime_ms_mean", "km_mean"), selected)
    data = read_plot_data(out, name)
    fig, ax = plt.subplots(figsize=(7.6, 4.8), layout="constrained")
    markers = dict(zip(levels, ("o", "s", "^", "D"), strict=False))
    for row in data:
        ax.scatter(float(row["runtime_ms_mean"]), float(row["km_mean"]), marker=markers[row["level"]],
                   color=COLORS[row["algo"]], s=60)
    ax.set(title=f"Solver runtime and distance (n={n} cases)", xlabel="Mean solver runtime (ms, log scale)",
           ylabel="Mean distance (km)", xscale="log")
    handles = [Line2D([], [], marker="o", linestyle="none", color=COLORS[algo], label=LABELS[algo]) for algo in algos]
    handles.extend(Line2D([], [], marker=markers[level], linestyle="none", color="#555555", label=level.title())
                   for level in levels)
    if data:
        ax.legend(handles=handles, ncols=3, loc="upper center", bbox_to_anchor=(0.5, -0.22), frameon=False)
    ax.grid(alpha=0.2)
    save_figure(fig, out, name)


def main(argv: list[str] | None = None) -> int:
    """Read summary.json and render the E1 graphs from their companion CSVs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        summary = read_json(args.results_dir / "summary.json")
        rows = [{"level": level, "algo": algo, **metrics}
                for level, algorithms in summary["by_level"].items() for algo, metrics in algorithms.items()]
        levels = [level for level in LEVELS + ["edge"] if any(row["level"] == level for row in rows)]
        algos = [algo for algo in ALGOS_DET + ALGOS_STOCH if any(row["algo"] == algo for row in rows)]
        if not rows or not levels or not algos:
            raise ValueError("The experiment summary has no benchmark data")
        n = summary["conditions"]["n_cases"]
        out = args.out_dir or args.results_dir / "plots"
        configure_style()
        _bars(rows, levels, algos, n, out, "km_mean", "km_by_level", "Distance by difficulty", "Mean distance (km)")
        _bars(rows, levels, algos, n, out, "makespan_mean", "makespan_by_level", "Makespan by difficulty",
              "Mean makespan (min)")
        _scatter(rows, levels, algos, n, out)
        print(f"Wrote 3 plots and their CSVs to {out}")
    except (ValueError, OSError, KeyError, csv.Error) as exc:
        parser.exit(1, f"Error: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
