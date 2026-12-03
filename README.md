# AIitochka — Scooter Rebalancing

## Run the application

1. Clone or download [the repository](https://github.com/ixkci/AIitochka).
2. Open `scooter-dispatch-3d.html` in a modern browser with WebAssembly and WebGL support. Keep the repository's directory structure: the page needs `src/dispatch/` alongside it.
3. Wait for the algorithm list and initial plan to load. The initial case is `edge_closure_detour`.

The application works locally and offline. No Python installation, npm build or server is required. It runs the Python planning package and the official benchmark evaluator through bundled Pyodide; JavaScript displays and replays the resulting routes.

## Use the simulator

- **Load JSON** imports a benchmark-v2 case or an Innopolis map document.
- **Algorithm** selects Official greedy, Nearest, Hill climber, Simulated annealing or Genetic.
- **Objective** selects total distance (`km`) or last-van finish time (`makespan`). A plan is calculated automatically after loading a case or changing these selections.
- **Start / Pause / Resume**, **Simulation speed**, **Next closure** and **Run to end** control playback.
- **Allocation plan** shows starting, target and final station stocks. **Route sheet** shows each van's stops, road paths and travel times; expand a row to inspect the path.
- **Close road → Pick on map** lets you select a road before the run finishes. Python recalculates the remaining paths, keeping the stops and already driven route. A van already on an edge finishes that edge. Some closures can make a route infeasible; any error is shown in the interface.
- **Compare algorithms** calculates results for the loaded case.
- **Download solution JSON** exports a complete solution with explicit road edge IDs.

The browser uses live closures and algorithm seed `0`. It has no separate Run button or mode selector. **Map time** changes lighting; it does not rewind the simulation. **Reset** reloads the current scenario; reload the original JSON to remove a manually added closure.

### Innopolis

Use **Load JSON** to open `innopolis-scenario.json` or a file from `innopolis/cases/`:

- `innopolis_easy.json`, `innopolis_medium.json`, `innopolis_hard.json`: evening scenarios.
- `innopolis_<level>_morning.json`, `innopolis_<level>_daytime.json`, `innopolis_<level>_night.json`: other periods, where `<level>` is `easy`, `medium` or `hard`.

Each file runs one period. There is no automatic full-day playback. Road geometry comes from OpenStreetMap; stocks, targets and traffic assumptions are synthetic. Scooters move through van transport, not simulated customer rentals.

## Optional Python CLI

Use Python **3.11+** and run commands from the repository root. `python` below means that interpreter; use `python3` or `py -3` if needed.

For CLI runs, extract the original shared `benchmarks_v2/` archive next to `pyproject.toml`. It is excluded from Git. Alternatively, set `SCOOTERS_BENCHMARK_DIR` to the directory containing `benchmark.py`. The browser's built-in demo does not require this archive.

```sh
python -m venv .venv
```

Activate the environment:

```sh
# Linux / macOS / WSL
source .venv/bin/activate
# Windows PowerShell instead
.venv\Scripts\Activate.ps1
```

Install, solve and independently check a control case:

```sh
python -m pip install -e ".[test]"
python -m scooters.cli solve benchmarks_v2/cases/edge_closure_detour.json --algo nearest --objective km --mode live --out solution.json
python -m scooters.cli check benchmarks_v2/cases/edge_closure_detour.json solution.json
```

Expected control result: `complete: true`, distance **4.90 km**, makespan **8.00 min**. More options: `python -m scooters.cli solve --help`.

The CLI accepts raw benchmark-v2 cases. Geographic Innopolis documents wrap their case under `scenario`; extract that object before passing it to the CLI. Loading the original document directly is supported by the browser.

## Optional API, tests and experiments

```sh
# Optional FastAPI service; documentation: http://127.0.0.1:8000/docs
python -m uvicorn api.server:app --host 127.0.0.1 --port 8000

# Tests, with the benchmark archive available
python -m pytest -q

# Small experiment; replace /tmp/... with a local writable path on Windows
python -m pip install -e ".[experiments]"
python -m experiments.run_all --subset stratified300 --limit 6 --out /tmp/aiitochka-small.csv
```

The HTML application does not use the API server. Currently the API case catalogue does not handle the geographic Innopolis wrappers, and its full-day endpoint expects absent schematic-period files. Use the browser's **Load JSON** for the geographic demo.

Published statistics are in `experiments/results/` and cover **300 selected benchmark cases**, not all 1,000. See [the results report](experiments/results/RESULTS.md) and [summary.json](experiments/results/summary.json). There is no current `experiments/results/astar/` directory.

If using Make: `make demo` runs a CLI solve/check, not the browser; `make frontend` is a legacy target for an absent frontend package. `make innopolis` generates schematic cases, not the geographic map files.

## After changing Python code

Run `python tools/build-browser-python.py` to update the Python sources embedded in `src/dispatch/data/python-sources.js`. This command needs `benchmarks_v2/benchmark.py` at the repository root. Keep the regenerated bundle with the Python changes.
