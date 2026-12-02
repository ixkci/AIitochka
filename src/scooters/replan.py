"""P0 rerouting from the current junction to the same next stop."""

from .model import PathMap, Problem
from .routing import DistanceRouter
from .state import TruckState


def replan_at(problem: Problem, state_snapshot: TruckState, closed: frozenset[str], *,
              router: DistanceRouter | None = None, planned: PathMap | None = None,
              by_distance: bool = True) -> tuple[str, ...] | None:
    """Return a replacement suffix and optionally refresh subsequent legs in place."""
    if state_snapshot.edge_in_progress is not None:
        raise ValueError("Replanning requires a truck at a junction")
    stop = state_snapshot.stops[state_snapshot.stop_index]
    target = problem.stations[stop.station_id].node_id
    if router is not None and by_distance:
        future = state_snapshot.stops[state_snapshot.stop_index:]
        nodes = (state_snapshot.node, *(problem.stations[s.station_id].node_id for s in future))
        driven = sum(router.weights[e][0] for e in state_snapshot.edge_ids)
        route = router.route(nodes, closed, router.deadline - driven)
        if route is not None:
            if planned is not None:
                for i, edges in enumerate(route.paths):
                    planned[state_snapshot.id, state_snapshot.stop_index + i] = edges
            return route.paths[0]
    path = (router.path(state_snapshot.node, target, closed, False) if router is not None
            else problem.graph.shortest(state_snapshot.node, target, closed))
    return path[0] if path is not None else None
