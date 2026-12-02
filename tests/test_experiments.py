"""Exercise the experiment CLI, official reference checks and case weighting."""

from __future__ import annotations

import csv

import pytest

from experiments import aggregate, run_all
from experiments.config import CSV_FIELDS, select_cases
from scooters.io import benchmark_dir


def test_runner_columns_case_limit_and_resume(tmp_path):
    path = tmp_path / "results.csv"
    args = ["--limit", "6", "--algos", "official_greedy,nearest", "--out", str(path)]
    assert run_all.main(args) == 0
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert tuple(reader.fieldnames) == CSV_FIELDS
        rows = list(reader)
    assert len(rows) == 12
    assert len({row["case_id"] for row in rows}) == 6
    assert {row["difficulty"] for row in rows} == {"easy", "medium", "hard"}
    assert all(row["algo_seed"] == "0" and row["status"] == "ok" for row in rows)
    original = path.read_bytes()
    assert run_all.main([*args, "--resume"]) == 0
    assert path.read_bytes() == original


def test_solver_exception_becomes_an_error_row_and_the_next_case_runs(tmp_path, monkeypatch):
    path = tmp_path / "errors.csv"
    pipeline = run_all.run_pipeline
    first, *_ = select_cases("stratified300")

    def sometimes_raises(case, *args, **kwargs):
        if case["id"] == first.id:
            raise RuntimeError("solver test failure")
        return pipeline(case, *args, **kwargs)

    monkeypatch.setattr(run_all, "run_pipeline", sometimes_raises)
    assert run_all.main(["--limit", "2", "--algos", "nearest", "--out", str(path)]) == 0
    failed, succeeded = run_all.read_rows(path)
    assert failed["status"] == "error" and "solver test failure" in failed["error"]
    assert succeeded["status"] == "ok" and succeeded["complete"] == "True"


def test_aggregate_uses_equal_case_weights_and_paired_gains(tmp_path):
    path = tmp_path / "input.csv"
    output = tmp_path / "reports"
    baseline = tmp_path / "baseline.csv"

    def run(case: str, algo: str, seed: int, km: float, complete: bool = True) -> dict:
        return dict(case_id=case, difficulty="easy", period="daytime", algo=algo, algo_seed=seed,
                    mode="known", objective="km", status="ok", error="", complete=complete,
                    unmet_target=0 if complete else 5, makespan_min=km * 2, distance_km=km,
                    vehicle_min=km * 3, reroute_count=0, runtime_ms=km * 4)

    reference = [run(case, "official_greedy", 0, km) for case, km in zip("abc", (10, 20, 0), strict=True)]
    rows = reference + [run("a", "genetic", 0, 2), run("a", "genetic", 1, 6), run("b", "genetic", 0, 16),
                        run("b", "genetic", 1, 0, complete=False), run("c", "genetic", 0, 2)]
    aggregate.write_csv(path, CSV_FIELDS, rows)
    published = [dict(case_id=row["case_id"], method="greedy", status=row["status"], complete=row["complete"],
                      unmet_target=row["unmet_target"], distance_km=row["distance_km"],
                      makespan_minutes=row["makespan_min"], vehicle_minutes=row["vehicle_min"]) for row in reference]
    aggregate.write_csv(baseline, tuple(published[0]), published)

    args = ["--input", str(path), "--baseline", str(baseline), "--out-dir", str(output), "--subset", "stratified(3)"]
    assert aggregate.main(args) == 0
    data = run_all.read_json(output / "summary.json")
    assert data["conditions"]["n_cases"] == 3
    assert data["conditions"]["seeds"] == [0, 1]
    assert data["by_level"]["easy"]["genetic"] == pytest.approx(
        dict(km_mean=22 / 3, makespan_mean=44 / 3, runtime_ms_mean=88 / 3,
             complete_rate=5 / 6, km_gain_pct_mean=40),
    )

    published[0]["distance_km"] += 0.03
    aggregate.write_csv(baseline, tuple(published[0]), published)
    with pytest.raises(SystemExit) as exc:
        aggregate.main(args)
    assert exc.value.code == 1


def test_baseline_route_policy_and_live_replan_telemetry():
    cases = select_cases("all")
    reference = next(case for case in cases if case.id == "easy_daytime_s106")
    detour = next(case for case in cases if case.id == "edge_closure_detour")
    jobs = list(run_all.make_jobs([reference], ["official_greedy"], [7, 9], ["known"], "km", 1.0))
    outputs = list(run_all.run_jobs(jobs, 1))
    assert len(outputs) == 1 and outputs[0]["row"]["algo_seed"] == 0
    row = {key: str(value) for key, value in outputs[0]["row"].items()}
    assert aggregate.verify_baseline([row], benchmark_dir() / "results" / "baseline.csv") == 1

    live_jobs = list(run_all.make_jobs([detour], ["official_greedy"], [0], ["live"], "km", 1.0, details=True))
    result, = run_all.run_jobs(live_jobs, 1)
    assert result["row"]["reroute_count"] == 1
    assert result["replans"][0]["new_path"] == ["X_C", "C_D"]
