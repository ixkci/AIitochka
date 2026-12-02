PYTHON ?= python
EXPERIMENTS_SMALL_ARGS ?=

.PHONY: install test api frontend demo experiments-small experiments-full innopolis

install:
	$(PYTHON) -m pip install -e ".[test]"
ifneq ($(wildcard frontend/package.json),)
	npm --prefix frontend install
endif

test:
	$(PYTHON) -m pytest -q

api:
	$(PYTHON) -m uvicorn api.server:app --host 127.0.0.1 --port 8000

demo:
	$(PYTHON) -m scooters.cli solve benchmarks_v2/cases/edge_closure_detour.json --mode live --out demo_solution.json
	$(PYTHON) -m scooters.cli check benchmarks_v2/cases/edge_closure_detour.json demo_solution.json

frontend:
	$(if $(wildcard frontend/package.json),npm --prefix frontend run dev,$(error The role 3 frontend package is missing))

experiments-small:
	$(PYTHON) -m experiments.run_all --subset stratified300 --limit 6 --out experiments/results/small.csv $(EXPERIMENTS_SMALL_ARGS)

experiments-full:
	$(PYTHON) -m experiments.run_all --subset stratified300
	$(PYTHON) -m experiments.aggregate
	$(PYTHON) -m experiments.plots

innopolis:
	$(PYTHON) -m innopolis.build_case
