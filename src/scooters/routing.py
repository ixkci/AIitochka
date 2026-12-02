"""Optimize the roads for a fixed sequence of stops under a shared deadline."""

from functools import lru_cache
from itertools import pairwise
from typing import NamedTuple

from .graph import GeometricBounds, Graph, PathResult
from .model import PathMap, Plan, Problem
from .objective import tick_scale, ticks
from .state import EPS

ROUTING_POLICIES = ("auto", "fastest", "distance")
PATHFINDING_METHODS = ("astar", "dijkstra")


def resolve_routing(routing: str, objective: str) -> str:
    if routing not in ROUTING_POLICIES:
        raise ValueError(f"Unknown routing policy: {routing}")
    if routing == "distance" and objective != "km":
        raise ValueError("Distance routing requires objective=km")
    if routing == "auto":
        return "distance" if objective == "km" else "fastest"
    return routing


class Route(NamedTuple):
    minutes: int
    km: int
    paths: tuple[tuple[str, ...], ...]


class DistanceRouter:
    """Use a minimum-distance fast path and combine Pareto frontiers when time binds."""

    def __init__(self, graph: Graph, deadline: float, *, pathfinding: str = "astar") -> None:
        if pathfinding not in PATHFINDING_METHODS:
            raise ValueError(f"Unknown pathfinding method: {pathfinding}")
        self.graph = graph
        edges = graph.edges.values()
        self.time_scale = tick_scale([deadline, *(edge.minutes for edge in edges)])
        self.km_scale = tick_scale(edge.km for edge in edges)
        self.deadline = ticks(deadline, self.time_scale) + ticks(EPS, self.time_scale)
        self.weights = {edge.id: (ticks(edge.minutes, self.time_scale), ticks(edge.km, self.km_scale)) for edge in edges}
        geometry = GeometricBounds(graph, self.weights) if pathfinding == "astar" else None
        self.geometry = geometry if geometry is not None and geometry.available else None
        self.pathfinding = "astar" if self.geometry is not None else "dijkstra"
        self.max_leg_km = max(0, len(graph.nodes) - 1) * max((km for _, km in self.weights.values()), default=0)
        self.path = lru_cache(maxsize=16384)(self._path)
        self._options = lru_cache(maxsize=4096)(self._leg_options)
        self.route = lru_cache(maxsize=2048)(self._route)

    def _path(self, src: str, dst: str, closed: frozenset[str], by_distance: bool) -> PathResult | None:
        bounds = self.geometry.for_target(dst) if self.geometry is not None else None
        return self.graph.weighted_path(src, dst, closed, by_distance, self.weights, bounds=bounds)

    def measured_path(self, src: str, dst: str, closed: frozenset[str], by_distance: bool) -> PathResult | None:
        path = self.path(src, dst, closed, by_distance)
        if path is None:
            return None
        edges, minutes, km = path
        return edges, minutes / self.time_scale, km / self.km_scale

    def _leg_options(self, src: str, dst: str, closed: frozenset[str]) -> tuple[PathResult, ...]:
        bounds = self.geometry.for_target(dst) if self.geometry is not None else None
        return tuple(self.graph.bounded_paths(src, dst, closed, self.deadline, self.weights, bounds=bounds))

    def _route(self, nodes: tuple[str, ...], closed: frozenset[str], budget: int) -> Route | None:
        pairs = tuple(pairwise(nodes))
        cheapest = []
        for src, dst in pairs:
            path = self.path(src, dst, closed, True)
            if path is None:
                return None
            cheapest.append(path)
        minimum_distance_time = sum(path[1] for path in cheapest)
        if minimum_distance_time <= budget:
            return Route(minimum_distance_time, sum(path[2] for path in cheapest), tuple(p[0] for p in cheapest))

        fastest_suffix = [0] * (len(pairs) + 1)
        for i in range(len(pairs) - 1, -1, -1):
            src, dst = pairs[i]
            path = self.path(src, dst, closed, False)
            assert path is not None
            fastest_suffix[i] = fastest_suffix[i + 1] + path[1]
        if fastest_suffix[0] > budget:
            return None

        # A partial route slower and no shorter than another can never improve a remaining suffix.
        frontier = {0: (0, ())}
        for i, (src, dst) in enumerate(pairs):
            candidates = {}
            latest = budget - fastest_suffix[i + 1]
            for edges, minutes, km in self._options(src, dst, closed):
                for elapsed, (distance, prefix) in frontier.items():
                    finish, length = elapsed + minutes, distance + km
                    if finish <= latest and (finish not in candidates or length < candidates[finish][0]):
                        candidates[finish] = (length, (*prefix, edges))
            frontier = {}
            best_km = self.max_leg_km * len(pairs) + 1
            for elapsed, (distance, prefix) in sorted(candidates.items()):
                if distance < best_km:
                    frontier[elapsed] = (distance, prefix)
                    best_km = distance
        if not frontier:
            return None
        finish, (km, paths) = min(frontier.items(), key=lambda entry: (entry[1][0], entry[0]))
        return Route(finish, km, paths)

    def plan_paths(self, problem: Problem, plan: Plan, closed: frozenset[str], *, by_distance: bool = True) -> PathMap | None:
        paths = {}
        for tid, stops in plan.items():
            origin = problem.trucks[tid].start_node_id
            nodes = (origin, *(problem.stations[stop.station_id].node_id for stop in stops))
            if by_distance:
                route = self.route(nodes, closed, self.deadline)
                if route is None:
                    return None
                paths.update({(tid, i): path for i, path in enumerate(route.paths)})
            else:
                for i, (src, dst) in enumerate(pairwise(nodes)):
                    path = self.path(src, dst, closed, False)
                    if path is None:
                        return None
                    paths[tid, i] = path[0]
        return paths

    def totals(self, paths: PathMap) -> tuple[int, int]:
        times: dict[str, int] = {}
        distance = 0
        for (tid, _), path in paths.items():
            for edge in path:
                minutes, km = self.weights[edge]
                times[tid] = times.get(tid, 0) + minutes
                distance += km
        return distance, max(times.values(), default=0)
