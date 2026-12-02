"""Directed routing for a single traffic period."""

from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from heapq import heappop, heappush
from math import gcd, inf, isfinite, isqrt

from .objective import ticks

PathResult = tuple[tuple[str, ...], float, float]
Weights = Mapping[str, tuple[int, int]]


@dataclass(frozen=True, slots=True)
class Edge:
    id: str
    source: str
    target: str
    minutes: float
    km: float


class Graph:
    """Route with lexicographic edge weights, optionally guided by A*."""

    def __init__(self, case: dict) -> None:
        period = case["period"]
        self.nodes = frozenset(node["id"] for node in case["nodes"])
        self.coordinates = {node["id"]: (node.get("x_km"), node.get("y_km")) for node in case["nodes"]}
        self.edges = {
            item["id"]: Edge(item["id"], item["from"], item["to"],
                             item["travel_minutes"][period], item["distance_km"])
            for item in case["edges"]
        }
        self.outgoing: dict[str, list[Edge]] = defaultdict(list)
        for edge in self.edges.values():
            self.outgoing[edge.source].append(edge)
        self._cached_shortest = lru_cache(maxsize=16384)(self._shortest)

    def shortest(self, src: str, dst: str, closed: frozenset[str] = frozenset()) -> PathResult | None:
        """Minimize (minutes, distance) and return (edge IDs, minutes, km)."""
        return self._cached_shortest(src, dst, frozenset(closed), False)

    def shortest_distance(self, src: str, dst: str, closed: frozenset[str] = frozenset()) -> PathResult | None:
        """Minimize (distance, minutes) and return (edge IDs, minutes, km)."""
        return self._cached_shortest(src, dst, frozenset(closed), True)

    def shortest_within(self, src: str, dst: str, closed: frozenset[str], max_minutes: float) -> PathResult | None:
        """Minimize (distance, minutes) among paths within the travel-time limit."""
        return next(self.bounded_paths(src, dst, closed, max_minutes), None)

    def bounded_paths(self, src: str, dst: str, closed: frozenset[str], max_minutes: float,
                      weights: Weights | None = None, *, bounds: Weights | None = None) -> Iterator[PathResult]:
        """Yield the nondominated paths in order of distance and then minutes."""
        if src not in self.nodes or dst not in self.nodes:
            raise ValueError(f"Unknown graph endpoint: {src!r} or {dst!r}")
        if max_minutes < 0:
            return

        # A node can have several useful arrivals. Keep only labels that trade distance for time.
        frontier: dict[str, dict[int, tuple[float, float]]] = defaultdict(dict)
        frontier[src][0] = (0, 0)
        history = [(src, -1, "")]
        start_time, start_km = bounds[src] if bounds is not None else (0, 0)
        if start_time > max_minutes:
            return
        queue = [(start_km, start_time, 0, 0, 0)]
        while queue:
            _, _, km, minutes, label = heappop(queue)
            node = history[label][0]
            if label not in frontier[node]:
                continue
            if node == dst:
                route = []
                previous = label
                while previous:
                    _, previous, edge_id = history[previous]
                    route.append(edge_id)
                yield tuple(reversed(route)), minutes, km
                continue
            for edge in self.outgoing.get(node, ()):
                if edge.id in closed:
                    continue
                edge_minutes, edge_km = weights[edge.id] if weights is not None else (edge.minutes, edge.km)
                next_km, next_minutes = km + edge_km, minutes + edge_minutes
                remaining_time, remaining_km = bounds[edge.target] if bounds is not None else (0, 0)
                if next_minutes + remaining_time > max_minutes:
                    continue
                labels = frontier[edge.target]
                if any(d <= next_km and t <= next_minutes for d, t in labels.values()):
                    continue
                dominated = [key for key, (d, t) in labels.items() if next_km <= d and next_minutes <= t]
                for key in dominated:
                    del labels[key]
                key = len(history)
                history.append((edge.target, label, edge.id))
                labels[key] = (next_km, next_minutes)
                heappush(queue, (next_km + remaining_km, next_minutes + remaining_time, next_km, next_minutes, key))

    def weighted_path(self, src: str, dst: str, closed: frozenset[str], by_distance: bool,
                      weights: Weights, *, bounds: Weights | None = None) -> PathResult | None:
        """Route using exact integer weights supplied by an optimizer."""
        if bounds is not None:
            return self._astar(src, dst, closed, by_distance, weights, bounds)
        return self._shortest(src, dst, closed, by_distance, weights)

    def _astar(self, src: str, dst: str, closed: frozenset[str], by_distance: bool,
               weights: Weights, bounds: Weights) -> PathResult | None:
        if src not in self.nodes or dst not in self.nodes:
            raise ValueError(f"Unknown graph endpoint: {src!r} or {dst!r}")
        start = bounds[src][::-1] if by_distance else bounds[src]
        queue = [(*start, 0, 0, src)]
        best = {src: (0, 0)}
        parent: dict[str, Edge] = {}
        while queue:
            _, _, primary, secondary, node = heappop(queue)
            if best[node] != (primary, secondary):
                continue
            if node == dst:
                route = []
                while node != src:
                    edge = parent[node]
                    route.append(edge.id)
                    node = edge.source
                minutes, km = (secondary, primary) if by_distance else (primary, secondary)
                return tuple(reversed(route)), minutes, km
            for edge in self.outgoing.get(node, ()):
                if edge.id in closed:
                    continue
                target = edge.target
                time_weight, km_weight = weights[edge.id]
                first, second = (km_weight, time_weight) if by_distance else (time_weight, km_weight)
                candidate = (primary + first, secondary + second)
                previous = best.get(target, (inf, inf))
                if candidate < previous:
                    best[target] = candidate
                    parent[target] = edge
                    lower_time, lower_km = bounds[target]
                    lower_first, lower_second = (lower_km, lower_time) if by_distance else (lower_time, lower_km)
                    heappush(queue, (candidate[0] + lower_first, candidate[1] + lower_second, *candidate, target))
                elif candidate == previous and target in parent:
                    # Preserve the predecessor that Dijkstra would settle first on an exact tie.
                    predecessor = parent[target].source
                    if (primary, secondary, node) < (*best[predecessor], predecessor):
                        parent[target] = edge
        return None

    def _shortest(self, src: str, dst: str, closed: frozenset[str], by_distance: bool,
                  weights: Weights | None = None) -> PathResult | None:
        if src not in self.nodes or dst not in self.nodes:
            raise ValueError(f"Unknown graph endpoint: {src!r} or {dst!r}")
        zero = 0 if weights is not None else 0.0
        queue = [(zero, zero, src)]
        best = {src: (zero, zero)}
        parent: dict[str, Edge] = {}
        while queue:
            primary, secondary, node = heappop(queue)
            if best[node] != (primary, secondary):
                continue
            if node == dst:
                route = []
                while node != src:
                    edge = parent[node]
                    route.append(edge.id)
                    node = edge.source
                minutes, km = (secondary, primary) if by_distance else (primary, secondary)
                return tuple(reversed(route)), minutes, km
            for edge in self.outgoing.get(node, ()):
                if edge.id in closed:
                    continue
                edge_minutes, edge_km = weights[edge.id] if weights is not None else (edge.minutes, edge.km)
                first, second = (edge_km, edge_minutes) if by_distance else (edge_minutes, edge_km)
                candidate = (primary + first, secondary + second)
                if candidate < best.get(edge.target, (inf, inf)):
                    best[edge.target] = candidate
                    parent[edge.target] = edge
                    heappush(queue, (*candidate, edge.target))
        return None


class GeometricBounds:
    """Exact lower bounds from Euclidean geometry scaled to the weakest road."""

    def __init__(self, graph: Graph, weights: Weights) -> None:
        values = [value for point in graph.coordinates.values() for value in point]
        self.points: dict[str, tuple[int, int]] = {}
        self.scales: list[tuple[int, int] | None] = [None, None]
        if values and all(type(value) is int or (type(value) is float and isfinite(value)) for value in values):
            # Use a centimetre grid for the heuristic only, then calibrate it on every road.
            self.points = {node: (ticks(x, 100_000), ticks(y, 100_000)) for node, (x, y) in graph.coordinates.items()}
            for edge in graph.edges.values():
                span = self._squared_span(edge.source, edge.target)
                if span == 0:
                    continue
                for i, weight in enumerate(weights[edge.id]):
                    square = weight * weight
                    limit = self.scales[i]
                    if limit is None or square * limit[1] < limit[0] * span:
                        self.scales[i] = (square, span)
            for i, ratio in enumerate(self.scales):
                if ratio is not None:
                    num, den = ratio
                    divisor = gcd(num, den)
                    self.scales[i] = (num // divisor, den // divisor)
        self.for_target = lru_cache(maxsize=128)(self._for_target)

    @property
    def available(self) -> bool:
        return all(scale is not None for scale in self.scales)

    def _squared_span(self, origin: str, destination: str) -> int:
        x, y = self.points[origin]
        u, v = self.points[destination]
        return (x - u) ** 2 + (y - v) ** 2

    def _for_target(self, destination: str) -> Weights | None:
        time_scale, km_scale = self.scales
        if time_scale is None or km_scale is None:
            return None
        if destination not in self.points:
            raise ValueError(f"Unknown graph endpoint: {destination!r}")
        return _TargetBounds(self.points, self.points[destination], time_scale, km_scale)


class _TargetBounds(dict[str, tuple[int, int]]):
    """Compute an estimate only for nodes touched by queries to this destination."""

    def __init__(self, points: Mapping[str, tuple[int, int]], destination: tuple[int, int],
                 time_scale: tuple[int, int], km_scale: tuple[int, int]) -> None:
        super().__init__()
        self.points = points
        self.x, self.y = destination
        self.time_num, self.time_den = time_scale
        self.km_num, self.km_den = km_scale

    def __missing__(self, node: str) -> tuple[int, int]:
        x, y = self.points[node]
        span = (x - self.x) ** 2 + (y - self.y) ** 2
        result = (isqrt(span * self.time_num // self.time_den), isqrt(span * self.km_num // self.km_den))
        self[node] = result
        return result
