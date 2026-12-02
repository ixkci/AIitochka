"""Per-run mutable truck state and the cumulative closure clock."""

from dataclasses import dataclass, field

from .graph import Edge
from .model import Closure, Stop

EPS = 1e-9  # Match the official deadline and closure comparisons.


@dataclass(slots=True)
class TruckState:
    id: str
    node: str
    stops: tuple[Stop, ...]
    capacity: int
    t: float = 0.0
    load: int = 0
    stop_index: int = 0
    edge_in_progress: Edge | None = None
    pending: tuple[str, ...] | None = None
    distance_km: float = 0.0
    leg: list[str] = field(default_factory=list)
    edge_ids: list[str] = field(default_factory=list)
    traversals: list[dict] = field(default_factory=list)
    visits: list[dict] = field(default_factory=list)
    reroutes: list[dict] = field(default_factory=list)
    unserved_stops: list[str] = field(default_factory=list)


class ClosureClock:
    """Reveal cumulative closures as the event queue advances."""

    def __init__(self, events: tuple[Closure, ...]) -> None:
        self._events = tuple(sorted(events, key=lambda event: event.at_minute))
        self._cursor = 0
        self._closed: frozenset[str] = frozenset()
        self._last = 0.0
        self.first_event: dict[str, float] = {}

    def closed_at(self, minute: float) -> frozenset[str]:
        if minute < self._last:
            self._cursor = 0
            self._closed = frozenset()
            self.first_event.clear()
        self._last = minute
        added = set()
        while self._cursor < len(self._events) and self._events[self._cursor].at_minute <= minute + EPS:
            event = self._events[self._cursor]
            added.update(event.edge_ids)
            for edge in event.edge_ids:
                self.first_event.setdefault(edge, event.at_minute)
            self._cursor += 1
        if added:
            self._closed = self._closed.union(added)
        return self._closed
