# E1 · Scooter redistribution benchmark

300 cases from `stratified300` with objective `km` and mode `known`. Stochastic seeds [0, 1, 2].

Use [summary.json](summary.json) as the sole source for numbers in the presentation. The table below and the three E1 plots are generated from its metrics.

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

Distance is the primary metric. Makespan is the finish time of the last van. Km gain is relative to published greedy on the same cases.
