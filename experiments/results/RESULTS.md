# Benchmark results

Published run date: **2026-12-02**, as recorded in [summary.json](summary.json). This report describes the existing measured results; updating the documentation does not constitute a new experiment run.

E1 covers **300 selected cases** from `stratified300`: 100 per easy/medium/hard level, objective `km`, mode `known`. The shared benchmark contains 1,000 cases; this table is not a full-archive run. Stochastic algorithms use seeds `0, 1, 2`; deterministic algorithms run once per case. [results.csv](results.csv) contains 3,300 run records.

Current published files are in **`experiments/results/`**, not `experiments/results/astar/`. Use [summary.json](summary.json) as the source for presentation numbers, [slide_benchmark.md](slide_benchmark.md) for the slide-ready table, and [plots/](plots/) for the headline figures and their CSV data.

Backend revision `49d119f` uses the `distance` routing policy for `km`. The team's planner uses A* on the selected inputs; the published official-greedy reference retains the benchmark's own routing. This backend also changes task pairing, vehicle assignment, and live replanning. Comparisons with earlier results measure the combined backend update, not the isolated effect of A*.

## E1: published benchmark comparison

| Level | Algorithm | Distance (km) | Makespan (min) | Runtime (ms) | Complete | Km gain |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| easy | `official_greedy` | 17.75 | 22.80 | 0.50 | 100.00% | 0.00% |
| easy | `nearest` | 11.59 | 16.33 | 0.56 | 100.00% | 32.79% |
| easy | `hill_climber` | 13.85 | 20.85 | 26.66 | 100.00% | 20.74% |
| easy | `simulated_annealing` | 13.85 | 20.85 | 26.42 | 100.00% | 20.74% |
| easy | `genetic` | 13.85 | 20.83 | 39.70 | 100.00% | 20.73% |
| medium | `official_greedy` | 72.28 | 62.78 | 3.29 | 100.00% | 0.00% |
| medium | `nearest` | 33.79 | 33.60 | 6.97 | 100.00% | 52.56% |
| medium | `hill_climber` | 48.68 | 51.83 | 369.57 | 100.00% | 32.45% |
| medium | `simulated_annealing` | 48.66 | 52.22 | 390.69 | 100.00% | 32.48% |
| medium | `genetic` | 49.10 | 52.76 | 113.83 | 100.00% | 31.83% |
| hard | `official_greedy` | 219.46 | 115.51 | 32.38 | 100.00% | 0.00% |
| hard | `nearest` | 85.18 | 56.44 | 77.08 | 100.00% | 60.60% |
| hard | `hill_climber` | 131.60 | 100.46 | 1277.80 | 100.00% | 39.97% |
| hard | `simulated_annealing` | 131.06 | 101.59 | 1326.96 | 100.00% | 40.21% |
| hard | `genetic` | 133.90 | 101.94 | 428.19 | 100.00% | 38.90% |

Distance, makespan and runtime use verified complete solutions. Seeds are averaged within a case before averaging across cases. Completion gives each case equal weight. Distance gain is paired with greedy on the same case and skips zero reference distance.

Validated 300 reference rows against `baseline.csv` with a tolerance of 0.02. The reference reconstructs the published greedy paths and verifies them with explicit `edge_ids`. Its road closures take effect at the published event times. The other E1 solvers plan around all known road closures from the start. Greedy is a heuristic baseline.

**Comparison limitation:** the reference and the other methods use different closure-information policies. The reported savings are relative to the published greedy reference; they do not isolate an algorithm-only improvement under identical planning information. Browser comparisons run in `live` mode and are not expected to reproduce this aggregate `known`-mode table.

Nearest has the lowest mean distance among the compared methods at every published difficulty level. This does not establish global optimality, a win on every individual case, or performance on all 1,000 cases. Km gain is the mean of paired per-case percentage gains, not the percentage difference between the displayed group means.

[summary_by_level.csv](summary_by_level.csv) includes vehicle-minutes and additional statistics. The three permutation-search algorithms have a default cap of 5,000 evaluations, with time limits of 3 seconds for hill climbing and simulated annealing and 5 seconds for genetic search. Nearest and official greedy do not use this task-permutation search budget. Runtime measures the solver call, not the complete pipeline, browser initialisation or rendering. Time limits and runtime measurements depend on the machine.

## Reproduce

Use Python 3.11+ and run commands from the repository root. Extract the shared `benchmarks_v2` archive there, including its evaluator, cases, manifest and published baseline, or set `SCOOTERS_BENCHMARK_DIR` to that archive directory.

Write fresh results into a separate directory to preserve the published artefacts. The commands below use `/tmp/aiitochka-reproduce`; on Windows substitute a writable local path. A full E1 reproduction can take substantial time.

```sh
python -m pip install -e ".[experiments]"
python -m experiments.run_all --subset stratified300 --objective km --mode known --seeds 0,1,2 --workers 1 --out /tmp/aiitochka-reproduce/results.csv
python -m experiments.aggregate --input /tmp/aiitochka-reproduce/results.csv --out-dir /tmp/aiitochka-reproduce
python -m experiments.plots --results-dir /tmp/aiitochka-reproduce
```

For a quick check, add `--limit 6` to the runner and use a different output filename. To explicitly request all 1,000 cases, use `--subset all`; that is a different experiment from the published E1 table. The Make target `experiments-full` still selects `stratified300` and writes into the published results directory.

## Detailed experiments

- **E3:** [live_vs_known_runs.csv](detailed/live_vs_known_runs.csv) contains 960 runs on 120 cases, comparing nearest and genetic search under `known` and `live` closures. Its `reroute_count` records the team's runtime replan trace, not the official evaluator's automatic-rerouting counter. [live_replan_example.json](detailed/live_replan_example.json) provides an example.
- **E6:** [convergence.csv](detailed/convergence.csv) covers three cases and plots the best evaluator score relative to the initial score, with a one-standard-deviation band across seeds. The plotted score is not simply distance in kilometres.
- **E5 — historical inputs:** [innopolis_runs.csv](detailed/innopolis_runs.csv) contains 68 runs on four earlier schematic period cases. Those input files are no longer present under the expected names. These results do **not** describe the current twelve geographic `innopolis-map` documents.

Reproduce E3 and E6 separately from E1:

```sh
python -m experiments.detailed --experiment E3 --experiment E6 --out-dir /tmp/aiitochka-reproduce/detailed --workers 1
```

**Current E5 limitation:** the runner expects a raw benchmark-v2 case, while the geographic Innopolis files store it under `scenario`. E5 currently produces error rows on those documents; it requires an input-format adaptation before a fresh geographic comparison. Do not run E5 over the published output directory or present its historical CSV as current geographic results. The full-day helper also expects the old four filenames; the browser currently loads one period at a time.
