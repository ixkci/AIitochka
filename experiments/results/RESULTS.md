# Benchmark results

300 cases from `stratified300` with objective `km` and mode `known`. Stochastic seeds [0, 1, 2]. Run date 2026-12-02.

| Level | Algorithm | Distance (km) | Makespan (min) | Runtime (ms) | Complete | Km gain |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| easy | `official_greedy` | 17.75 | 22.80 | 0.64 | 100.00% | 0.00% |
| easy | `nearest` | 11.63 | 16.29 | 0.14 | 100.00% | 32.57% |
| easy | `hill_climber` | 15.21 | 18.54 | 33.75 | 100.00% | 12.78% |
| easy | `simulated_annealing` | 15.21 | 18.54 | 36.87 | 100.00% | 12.78% |
| easy | `genetic` | 15.23 | 18.62 | 66.64 | 100.00% | 12.65% |
| medium | `official_greedy` | 72.28 | 62.78 | 4.02 | 100.00% | 0.00% |
| medium | `nearest` | 34.42 | 33.50 | 1.88 | 100.00% | 51.68% |
| medium | `hill_climber` | 55.53 | 47.37 | 168.54 | 100.00% | 22.89% |
| medium | `simulated_annealing` | 55.46 | 47.29 | 178.48 | 100.00% | 22.99% |
| medium | `genetic` | 56.87 | 48.54 | 98.90 | 100.00% | 20.99% |
| hard | `official_greedy` | 219.46 | 115.51 | 48.05 | 100.00% | 0.00% |
| hard | `nearest` | 86.87 | 56.23 | 27.58 | 100.00% | 59.84% |
| hard | `hill_climber` | 164.73 | 87.97 | 468.43 | 100.00% | 24.80% |
| hard | `simulated_annealing` | 162.14 | 87.06 | 490.89 | 100.00% | 26.00% |
| hard | `genetic` | 167.77 | 88.91 | 214.52 | 100.00% | 23.36% |

Distance, makespan and runtime use verified complete solutions. Seeds are averaged within a case before averaging across cases. Completion gives each case equal weight. Distance gain is paired with greedy on the same case and skips zero reference distance.

Validated 300 reference rows against `baseline.csv` with a tolerance of 0.02. The reference reconstructs the published greedy paths and verifies them with explicit `edge_ids`. Its road closures take effect at the published event times. The other E1 solvers plan around all known road closures from the start. Greedy is a heuristic baseline.

`summary_by_level.csv` includes vehicle-minutes. The default solver budget is 5,000 evaluations with time limits of 3 seconds for hill climbing and simulated annealing and 5 seconds for the genetic algorithm. Runtime measures the solver call.

## Reproduce

Use Python 3.11+ and extract the shared `benchmarks_v2` archive at the repository root.

```sh
python -m pip install -e ".[experiments]"
python -m experiments.run_all --subset "stratified300" --limit 300 --mode known --objective km --algos official_greedy,nearest,hill_climber,simulated_annealing,genetic --seeds 0,1,2
python -m experiments.aggregate --subset "stratified300"
python -m experiments.plots
```

Run `make experiments-small` for a six-case check and `make experiments-small EXPERIMENTS_SMALL_ARGS=--resume` to confirm that it skips existing rows.

Run `python -m experiments.detailed` for E3 and E6. The E3 `reroute_count` counts replans from the runtime trace. E6 plots the best evaluator score relative to the initial score, with a one-standard-deviation band across seeds. Use `python -m experiments.detailed --experiment E5` for the optional Innopolis period comparison.
