# Scooter redistribution algorithms

The primary objective is total distance in kilometers. Makespan, the finish time of the last truck, breaks ties for task orders with equal distance. Vehicle minutes are reported as a metric. The permutation solvers receive this ranking through the evaluator's scalar cost.

## Official greedy

- Delegates route construction to the benchmark's `greedy(case)` solver.
- The benchmark pairs a surplus station with a deficit station and favors the truck that can finish the transfer first.
- The adapter converts the benchmark response to the shared plan format.
- There are no search parameters or random draws in the adapter.
- For each transfer, the benchmark can consider every surplus station and truck, with shortest-path lookups for those candidates.
- This provides the official comparison baseline, with limited lookahead across transfers.

## Nearest

- The earliest available truck selects the closest station where it can pick up or drop off scooters.
- Truck IDs break ties in availability. Distance, travel minutes, and station ID determine station priority, in that order.
- A pickup uses the smaller of free truck capacity and station surplus. A drop uses the smaller of truck load and station deficit.
- Per stop, the search sorts the trucks and can scan every station for each truck, including shortest-path lookups.
- The rule is deterministic and can build a plan without evaluating task permutations.
- It uses full-graph estimates and can send trucks on locally short trips that increase total travel time.

## Hill climber

- Starts at the greedy task order and immediately accepts the first neighbor with a lower cost.
- A neighbor is a swap, insertion, or reversal of a contiguous slice.
- After `5 * n_tasks` consecutive trials without a local improvement, it restarts from the best order with `max(2, n_tasks // 10)` random swaps.
- Each trial takes `O(n_tasks)` work to copy or edit the permutation plus one objective evaluation.
- Restarts let the search explore beyond a local minimum while retaining the best solution seen.
- The sampled neighborhood and restart perturbation influence how much of the search space the solver explores.

## Simulated annealing

- Starts at the greedy task order and proposes swaps, insertions, or slice reversals.
- The starting temperature is 5% of the greedy cost and cools geometrically toward 0.1% of that temperature over the evaluation budget.
- A more expensive order is accepted with probability `exp(-delta / T)` at positive temperature.
- Each trial takes `O(n_tasks)` work to copy or edit the permutation plus one objective evaluation.
- Accepting uphill moves can escape local minima. The best order is retained separately.
- The cooling schedule depends on the objective scale and the configured evaluation limit.

## Genetic search

- Initializes 40 permutations with the greedy order and 39 random orders.
- Selects parents by three-way tournaments and uses partially mapped crossover with probability 0.9.
- Applies a swap mutation to each new individual with probability 0.2 and carries over the two elites.
- Each complete generation after initialization evaluates 38 new orders, with `O(n_tasks)` permutation work per child and an elite sort per generation.
- A diverse population explores several parts of the search space while elitism retains good orders.
- Initialization consumes up to 40 evaluations, and short budgets may allow few generations.
