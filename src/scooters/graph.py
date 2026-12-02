"""Directed routing for a single traffic period."""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from heapq import heappop, heappush
from math import inf

PathResult = tuple[tuple[str, ...], float, float]


@dataclass(frozen=True, slots=True)
class Edge:
    id: str
    source: str
    target: str
    minutes: float
    km: float


class Graph:
    """Use Dijkstra with lexicographic edge weights."""

    def __init__(self, case: dict) -> None:
        period = case["period"]
        self.nodes = frozenset(node["id"] for node in case["nodes"])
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
        if src not in self.nodes or dst not in self.nodes:
            raise ValueError(f"Unknown graph endpoint: {src!r} or {dst!r}")
        if max_minutes < 0:
            return None

        # A node can have several useful arrivals. Keep only labels that trade distance for time.
        frontier: dict[str, dict[int, tuple[float, float]]] = defaultdict(dict)
        frontier[src][0] = (0.0, 0.0)
        history = [(src, -1, "")]
        queue = [(0.0, 0.0, 0)]
        while queue:
            km, minutes, label = heappop(queue)
            node = history[label][0]
            if label not in frontier[node]:
                continue
            if node == dst:
                route = []
                while label:
                    _, label, edge_id = history[label]
                    route.append(edge_id)
                return tuple(reversed(route)), minutes, km
            for edge in self.outgoing.get(node, ()):
                if edge.id in closed:
                    continue
                next_km, next_minutes = km + edge.km, minutes + edge.minutes
                labels = frontier[edge.target]
                if next_minutes > max_minutes or any(d <= next_km and t <= next_minutes for d, t in labels.values()):
                    continue
                dominated = [key for key, (d, t) in labels.items() if next_km <= d and next_minutes <= t]
                for key in dominated:
                    del labels[key]
                key = len(history)
                history.append((edge.target, label, edge.id))
                labels[key] = (next_km, next_minutes)
                heappush(queue, (next_km, next_minutes, key))
        return None

    def _shortest(self, src: str, dst: str, closed: frozenset[str], by_distance: bool) -> PathResult | None:
        if src not in self.nodes or dst not in self.nodes:
            raise ValueError(f"Unknown graph endpoint: {src!r} or {dst!r}")
        queue = [(0.0, 0.0, src)]
        best = {src: (0.0, 0.0)}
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
                first, second = (edge.km, edge.minutes) if by_distance else (edge.minutes, edge.km)
                candidate = (primary + first, secondary + second)
                if candidate < best.get(edge.target, (inf, inf)):
                    best[edge.target] = candidate
                    parent[edge.target] = edge
                    heappush(queue, (*candidate, edge.target))
        return None
