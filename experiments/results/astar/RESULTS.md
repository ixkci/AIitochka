# Benchmark results with A*

300 cases from `stratified300` with objective `km` and mode `known`. Stochastic seeds [0, 1, 2]. Run date 2026-12-02.

Backend revision `49d119f` uses the `distance` routing policy for `km`. A* is active for the planner on all selected inputs. This backend also changes task pairing, vehicle assignment, and live replanning. Comparisons with the earlier results measure the combined backend update.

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

`summary_by_level.csv` includes vehicle-minutes. The default solver budget is 5,000 evaluations with time limits of 3 seconds for hill climbing and simulated annealing and 5 seconds for the genetic algorithm. Runtime measures the solver call.

## Reproduce

Use Python 3.11+ and extract the shared `benchmarks_v2` archive at the repository root.

```sh
python -m pip install -e ".[experiments]"
python -m experiments.run_all --subset stratified300 --objective km --mode known --seeds 0,1,2 --workers 1 --out experiments/results/astar/results.csv
python -m experiments.aggregate --input experiments/results/astar/results.csv --out-dir experiments/results/astar
python -m experiments.plots --results-dir experiments/results/astar
python -m experiments.detailed --experiment E3 --experiment E6 --experiment E5 --out-dir experiments/results/astar/detailed --workers 1
```

The E3 `reroute_count` counts replans from the runtime trace. E6 plots the best evaluator score relative to the initial score, with a one-standard-deviation band across seeds. E5 compares the four standalone Innopolis periods.
