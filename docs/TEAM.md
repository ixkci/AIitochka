# Team AIitochka

All five members participated actively. Roles and Git account mappings were confirmed by Maksim. The team works without a management hierarchy.

| Member | Role | Contribution | Main files |
| --- | --- | --- | --- |
| Рома — `AaalekseevP` | 1A: algorithms | Official greedy adapter; nearest, hill climbing, simulated annealing and genetic search with PMX; shared algorithm contracts/registry, tests and explanations | `src/scooters/algorithms/`, `tests/test_algorithms.py`, `docs/algorithms_notes.md` |
| Эрнест — `ernest0507` / `ernestt_k` | 1B: core and routing | Data model, graph and A*/Dijkstra routing, task generation/decoder, parallel simulation, live replanning, benchmark integration, CLI/API, schematic Innopolis generator and day helper, core tests | `src/scooters/` outside algorithm implementations, `api/`, `innopolis/build_case.py`, `innopolis/day.py`, core tests, `docs/core_notes.md` |
| Ярослава — `Iaroslava` | 2: experiments | Experiment runner, aggregation and plots, detailed comparisons, benchmark validation and published statistics, including updated runs after the core/A* changes | `experiments/`, `tests/test_experiments.py` |
| Александр — `StreetSraker` | 3: interface | Offline 3D map and models, playback, road selection and closure controls, allocation/route views, comparisons/export, geographic Innopolis scenarios, real Python/Pyodide integration | `scooter-dispatch-3d.html`, `src/dispatch/`, `innopolis-scenario.json` |
| Максим — `IXKCI` / `ixkci` | 4: documentation, demo and coordination | Task allocation and coordination, consistency checks, documentation, presentation and defence-script drafts, demo and speaking/timing preparation | `README.md`, `docs/TEAM.md`, `docs/QA.md` |

## Evidence and scope



The original role descriptions are responsibilities; the implementation has evolved:

- The published benchmark experiment covers 300 selected cases, not the originally planned 1,000-case run.
- Customer scooter trips are not simulated. The browser animates van transport and runs one imported period at a time.
- The schematic full-day helper exists, but its expected input filenames are not currently present; it is distinct from the geographic browser demo.
- Rehearsal, final submission and defence delivery remain actions to carry out; this document does not certify that they have already happened.
