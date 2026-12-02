"""P0 rerouting from the current junction to the same next stop."""

from .model import Problem
from .state import TruckState


def replan_at(problem: Problem, state_snapshot: TruckState, closed: frozenset[str]) -> tuple[str, ...] | None:
    """Return a replacement leg suffix without modifying stops or truck state."""
    if state_snapshot.edge_in_progress is not None:
        raise ValueError("Replanning requires a truck at a junction")
    stop = state_snapshot.stops[state_snapshot.stop_index]
    target = problem.stations[stop.station_id].node_id
    path = problem.graph.shortest(state_snapshot.node, target, closed)
    return path[0] if path is not None else None
