"""Validated case data and solver-facing plan types."""

from dataclasses import dataclass
from math import inf

from .graph import Graph


@dataclass(frozen=True, slots=True)
class Station:
    id: str
    node_id: str
    kind: str | None
    available: int
    target: int

    @property
    def delta(self) -> int:
        return self.available - self.target


@dataclass(frozen=True, slots=True)
class Truck:
    id: str
    start_node_id: str
    capacity: int


@dataclass(frozen=True, slots=True)
class Task:
    src: str
    dst: str
    qty: int


@dataclass(frozen=True, slots=True)
class Stop:
    station_id: str
    pickup: int = 0
    drop: int = 0


Plan = dict[str, list[Stop]]
PathMap = dict[tuple[str, int], tuple[str, ...]]


@dataclass(frozen=True, slots=True)
class Closure:
    at_minute: float
    edge_ids: frozenset[str]


@dataclass(frozen=True, slots=True)
class Problem:
    case: dict
    period: str
    deadline: float
    stations: dict[str, Station]
    trucks: dict[str, Truck]
    events: tuple[Closure, ...]
    graph: Graph
    tasks: tuple[Task, ...]
    planning_closed: frozenset[str] = frozenset()

    def minutes(self, node_a: str, node_b: str) -> float:
        path = self.graph.shortest(node_a, node_b, self.planning_closed)
        return path[1] if path is not None else inf

    def km(self, node_a: str, node_b: str) -> float:
        path = self.graph.shortest(node_a, node_b, self.planning_closed)
        return path[2] if path is not None else inf
