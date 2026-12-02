"""Build routes by visiting the nearest station with a feasible action."""

from __future__ import annotations

from math import isfinite
from random import Random
from typing import TYPE_CHECKING

from .base import Budget, Evaluator, SolveResult

if TYPE_CHECKING:
    from scooters.io import Problem


class Nearest:
    """Dispatch the earliest available truck to a nearby station."""

    name = "nearest"
    stochastic = False

    def solve(
        self, problem: Problem, ev: Evaluator, rng: Random, budget: Budget
    ) -> SolveResult:
        """Construct a plan on the full graph using distance, then minutes."""
        from scooters.io import from_official

        # ASSUMPTION: Use case records and from_official to avoid depending on
        # role 1B's internal station, truck, and stop representations.
        stations = {station["id"]: station for station in problem.case["stations"]}
        trucks = {truck["id"]: truck for truck in problem.case["trucks"]}
        balance = {sid: item["available"] - item["target"] for sid, item in stations.items()}
        positions = {tid: truck["start_node_id"] for tid, truck in trucks.items()}
        loads = {tid: truck["initial_load"] for tid, truck in trucks.items()}
        times = dict.fromkeys(trucks, 0.0)
        stops: dict[str, list[dict[str, str | int]]] = {tid: [] for tid in trucks}
        remaining = sum(-value for value in balance.values() if value < 0)

        while remaining or any(loads.values()):
            for tid in sorted(trucks, key=lambda tid: (times[tid], tid)):
                load = loads[tid]
                free = trucks[tid]["capacity"] - load
                node = positions[tid]
                candidates = []
                for sid, delta in balance.items():
                    if (delta > 0 and free > 0) or (delta < 0 and load > 0):
                        destination = stations[sid]["node_id"]
                        minutes = problem.minutes(node, destination)
                        if isfinite(minutes):
                            candidates.append((problem.km(node, destination), minutes, sid))
                if candidates:
                    _, minutes, sid = min(candidates)
                    break
            else:
                raise ValueError("No truck can reach a station with a feasible action")

            delta = balance[sid]
            pickup = min(free, max(0, delta))
            drop = min(load, max(0, -delta))
            balance[sid] += drop - pickup
            remaining -= drop
            loads[tid] += pickup - drop
            positions[tid] = stations[sid]["node_id"]
            times[tid] += minutes
            stops[tid].append({"station_id": sid, "pickup": pickup, "drop": drop})

        solution = {"routes": [{"truck_id": tid, "stops": stops[tid]} for tid in sorted(trucks)]}
        return SolveResult(order=None, plan=from_official(solution), history=[], evals=0)
