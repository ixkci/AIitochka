"""Small fixtures for testing the solvers without the production pipeline."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StubStop:
    """Represent one pickup or drop at a station."""

    station_id: str
    pickup: int = 0
    drop: int = 0


StubPlan = dict[str, list[StubStop]]


class StubProblem:
    """Provide a raw case and trivial travel times for four stations."""

    def __init__(self) -> None:
        """Start with seven scooters to redistribute across two trucks."""
        self.case = {
            "stations": [
                {"id": "c", "node_id": "C", "available": 3, "target": 0},
                {"id": "a", "node_id": "A", "available": 4, "target": 0},
                {"id": "d", "node_id": "D", "available": 0, "target": 4},
                {"id": "b", "node_id": "B", "available": 0, "target": 3},
            ],
            "trucks": [
                {"id": tid, "start_node_id": "X", "capacity": 10, "initial_load": 0}
                for tid in ("v1", "v0")
            ],
        }

    def minutes(self, start: str, end: str) -> float:
        """Give every trip between distinct nodes the same duration."""
        return float(start != end)

    def km(self, start: str, end: str) -> float:
        """Give every trip between distinct nodes the same distance."""
        return float(start != end)


class StubEvaluator:
    """Score seven tasks using toy distance and makespan metrics."""

    tasks = (("a", "b"), ("a", "b"), ("a", "d"), ("a", "d"), ("c", "b"), ("c", "d"), ("c", "d"))
    n_tasks = len(tasks)

    def __init__(self) -> None:
        """Track how many times cost is called."""
        self.calls = 0

    def cost(self, order: list[int]) -> float:
        """Score a valid permutation and reject malformed permutations."""
        assert sorted(order) == list(range(self.n_tasks))
        self.calls += 1
        distance_km, makespan_minutes = self.metrics(order)
        # Toy distances are whole kilometers and makespan is below 100 minutes.
        return distance_km + makespan_minutes / 100

    def metrics(self, order: list[int]) -> tuple[int, int]:
        """Return toy distance and makespan in objective priority order."""
        inversions = sum(left > right for index, left in enumerate(order) for right in order[index + 1 :])
        return 10 + inversions, 20 - order[0]

    def decode(self, order: list[int]) -> StubPlan:
        """Alternate one-scooter tasks between the two trucks."""
        plan: StubPlan = {"v0": [], "v1": []}
        for index, task in enumerate(order):
            source, destination = self.tasks[task]
            plan[f"v{index % 2}"].extend([StubStop(source, pickup=1), StubStop(destination, drop=1)])
        return plan

    def greedy_order(self) -> list[int]:
        """Return a deterministic starting order with a distance of 12 km."""
        return [0, 2, 1, 3, 5, 4, 6]
