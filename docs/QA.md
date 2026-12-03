# Defence Q&A

Twelve preparation questions. The named participant leads the answer; others can add details. Answers describe the current implementation and published results.

## 1. What is the objective, and how is validity checked?

**Ernest; support: Maksim.** Feasibility comes first. The primary objective is total van distance; makespan, the finish time of the last van, breaks distance ties. Vans run in parallel, so makespan is not the sum of their times. Capacity, stocks, deadlines and explicit road paths are checked by the unchanged shared `benchmark.py`. A complete result reaches all targets, serves the required stops and finishes with empty vans. A separate makespan objective is available. We do not claim global optimality of the fleet plan.

## 2. Do all five algorithms use the same decoder and budget?

**Roman; support: Ernest.** No. Official greedy delegates stop construction to the benchmark solver. Nearest constructs stops directly; the distance pipeline compares two variants. Hill climbing, simulated annealing and genetic search optimise transfer-task permutations through a common decoder. Only those three use the search evaluation budget: 5,000 evaluations, with default time limits of 3 seconds for hill climbing/annealing and 5 seconds for genetic search. All share the execution/verification pipeline.

## 3. Why A*, when is Dijkstra used, and what is actually optimal?

**Ernest.** A* uses coordinates and a conservative scale calibrated from edge weights as its lower bound. Without usable coordinates it falls back to Dijkstra; the tiny `edge_closure_detour` case has no coordinates. Distance routing considers travel-time feasibility under the deadline. Correct shortest-path search does not make station pairing, task ordering and vehicle assignment globally optimal. `--pathfinding dijkstra` allows a direct comparison of pathfinding methods.

## 4. How do hill climbing, simulated annealing and PMX work?

**Roman.** Hill climbing accepts improving swaps, insertions or reversals and perturbs the best order after stagnation. Annealing can accept worse moves with probability `exp(-delta / T)`, which decreases as temperature cools. Genetic search uses a population of 40 task orders, tournament selection, PMX crossover, swap mutation and elitism. PMX exchanges a segment and resolves duplicate IDs using a mapping, preserving a valid permutation. These are finite-budget searches without an optimality guarantee.

## 5. Why is nearest better than the search algorithms here?

**Roman; support: Iaroslava.** Nearest has the lowest mean distance on the published 300-case subset. It constructs stop plans directly, whereas the permutation searches use a fixed set of transfer tasks and a common decoder. That restriction and finite budgets are plausible explanations, not experimentally isolated causes. The result does not prove that nearest wins on every case or dataset. Better task pairing and vehicle-assignment neighbourhoods are potential improvements.

## 6. What do your statistics cover, and is the greedy comparison fully controlled?

**Iaroslava; support: Ernest.** The archive has 1,000 cases; published E1 statistics cover 300, with 100 per easy/medium/hard level, objective km, mode known. Stochastic seeds are 0/1/2; deterministic solvers run once. Seeds are averaged within each case before cases are averaged. All published E1 solutions are complete. The source is `experiments/results/summary.json`, backed by `results.csv`. The reference greedy reproduces the published baseline with closures at their event times, while the other E1 methods avoid known closed roads from the start. Savings therefore include different closure-information policies, not an isolated algorithm-only effect. The percentage is the mean of per-case savings, not the percentage difference between group means. Runtime measures the solver call, not page startup.

## 7. How do known/live closures differ, and why can the evaluator report zero reroutes?

**Ernest; support: Alexander.** Known planning excludes all scheduled closed edges from the beginning. Live planning starts on the open graph and recalculates remaining paths as events occur, retaining stops. A van finishes an edge it has already entered. The browser uses live mode, seed zero, and closes both road directions when selected. Our `replans` trace records these decisions; the browser counter uses it. The evaluator's `reroute_count` instead counts its automatic routing, so explicit edge paths can yield zero despite our own replanning. Arbitrary closures can remove all feasible detours or violate the deadline; errors must be reported honestly.

## 8. Is the UI connected to the real Python algorithms?

**Alexander; support: Ernest.** Yes. Bundled Pyodide runs the Python package and official evaluator in a Web Worker. JavaScript replays explicit routes and checks distance, makespan, completeness and shortfall against Python. Manual closures invoke Python replay too. The page does not require FastAPI. The embedded sources must be refreshed using `python tools/build-browser-python.py` after Python changes; they matched the current sources when this documentation was prepared.

## 9. What is real on the Innopolis map, and is there full-day simulation?

**Alexander; support: Ernest.** Road geometry comes from OpenStreetMap; stocks, targets and traffic assumptions are synthetic. Geographic scenarios use a shared 1,300-node graph and three vans, with different station subsets. The browser runs one imported period at a time. Lighting does not simulate demand or move scooters between periods. A separate schematic day helper exists, but its expected files are currently absent; the API catalogue also does not unwrap the geographic files. We do not present automatic geographic full-day playback as a completed feature.

## 10. What are the main limitations and next steps?

**Maksim; support: Ernest and Roman.** The model uses static snapshots, without customer rentals, charging or depot return. Heuristic results depend on representation, budget and seed. Live replanning changes paths rather than all task assignments. Next steps include repairing the geographic-case/API contract, comparisons under matching closure-information policies, stronger task/vehicle neighbourhoods and exact checks on small cases. Dynamic demand, rolling planning and real traffic data are longer-term extensions. Live Python integration already works and should not be listed as future work.

## 11. What did you reuse, and what can count as bonus functionality?

**Maksim; technical support: relevant owner.** We reuse the shared `benchmarks_v2` cases, evaluator and its greedy solver. Three.js/Pyodide are dependencies and OpenStreetMap supplies geographic data. Our other planners, core pipeline, experiment tooling and integrated interface are team work. Road blocking and live replanning are mandatory, so they alone are not bonus work. The geographic Innopolis/3D extension can be proposed as additional functionality; the judges decide the bonus. Include greedy explicitly on the third-party slide. Credit the supplying benchmark team by its actual name if available; do not invent it.

## 12. Who did what, and can you explain your own part?

**Maksim introduces; each participant answers for their part.** Roman: planning algorithms. Ernest: core, routing, execution, evaluator integration and API. Iaroslava: experiment runs and statistics. Alexander: 3D interface and Python integration. Maksim: documentation, defence/demo preparation and coordination. All five participated actively; [TEAM.md](TEAM.md) gives files and Git evidence. Implementation authorship is not inferred from merge counts. If asked about AI assistance, each member should answer factually about their own usage and checks; the course permits LLMs but expects understanding. GitHub use was authorised by the instructor in the course chat.
