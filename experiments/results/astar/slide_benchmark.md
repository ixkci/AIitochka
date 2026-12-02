# E1 · Scooter redistribution benchmark with A*

300 cases from `stratified300` with objective `km` and mode `known`. Stochastic seeds [0, 1, 2].

Use [summary.json](summary.json) as the sole source for numbers in the presentation. The table below and the three E1 plots are generated from its metrics.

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

Distance is the primary metric. Makespan is the finish time of the last van. Km gain is relative to published greedy on the same cases.
