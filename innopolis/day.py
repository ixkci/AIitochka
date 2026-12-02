"""Run consecutive Innopolis periods with the previous actual station stock."""

from scooters.io import read_json
from scooters.pipeline import RunResult, run_pipeline

from . import CASE_DIR, PERIODS


def run_day(algo: str, seed: int, objective: str = "km", mode: str = "known") -> list[RunResult]:
    results = []
    carry = None
    unusable = None
    for period in PERIODS:
        case_id = f"innopolis_{period}"
        if unusable is not None:
            result = RunResult(case_id, algo, seed, objective, mode, "error", None,
                               {"error": f"No usable station stock after {unusable}"}, [], [], [], 0.0)
        else:
            case = read_json(CASE_DIR / f"{case_id}.json")
            if carry is not None:
                for station in case["stations"]:
                    station["available"] = carry[station["id"]]
            result = run_pipeline(case, algo, seed, objective, mode)
            carry = result.metrics.get("final_stock")
            if carry is None or sum(carry.values()) != sum(s["target"] for s in case["stations"]):
                unusable = case_id
        results.append(result)
    return results
