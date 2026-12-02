"""Turn an order of fixed pickup-delivery tasks into feasible truck prefixes."""

from collections import deque
from dataclasses import replace
from functools import lru_cache
from math import inf

from .model import Plan, Problem, Stop, Task
from .objective import Score, tick_scale, ticks
from .state import EPS

MODES = ("known", "live")


def build_tasks(problem: Problem) -> tuple[Task, ...]:
    """Build fixed tasks, repairing greedy pairings to maximize reachable volume."""
    supply = {sid: s.delta for sid, s in problem.stations.items() if s.delta > 0}
    receivers = {sid: -delta for delta, sid in sorted((s.delta, s.id) for s in problem.stations.values()
                                                    if s.delta < 0)}
    if not supply:
        return ()

    graph, closed = problem.graph, problem.planning_closed
    origins = sorted({truck.start_node_id for truck in problem.trucks.values()})
    source_nodes = {src: problem.stations[src].node_id for src in supply}
    approach = {src: min((path[1] for origin in origins if (path := graph.shortest(origin, node, closed)) is not None),
                         default=inf) for src, node in source_nodes.items()}
    candidates = {}
    for dst in receivers:
        target = problem.stations[dst].node_id
        ranked = []
        for src, node in source_nodes.items():
            path = graph.shortest(node, target, closed)
            if path is not None and approach[src] + path[1] <= problem.deadline + EPS:
                ranked.append((path[2], path[1], src))
        candidates[dst] = [src for _, _, src in sorted(ranked)]

    start, end = object(), object()
    residual = {start: dict(sorted(supply.items())), end: {}}
    residual.update({src: {start: 0} for src in supply})
    residual.update({dst: {end: demand} for dst, demand in receivers.items()})
    residual[end].update(dict.fromkeys(receivers, 0))
    for dst, sources in candidates.items():
        for src in sources:
            limit = min(supply[src], receivers[dst])
            qty = min(residual[start][src], residual[dst][end], limit)
            residual[src][dst], residual[dst][src] = limit - qty, qty
            residual[start][src] -= qty
            residual[src][start] += qty
            residual[dst][end] -= qty
            residual[end][dst] += qty
    if any(residual[start].values()):
        _augment_flow(residual, start, end)

    tasks = []
    capacity = min(truck.capacity for truck in problem.trucks.values())
    unused = residual[start]
    for dst, sources in candidates.items():
        for src in sources:
            _add_tasks(tasks, src, dst, residual[dst][src], capacity)
        # Retain unmatched units as tasks so the permutation cost counts their deficits.
        deficit = residual[dst][end]
        if deficit:
            for src, available in unused.items():
                qty = min(available, deficit)
                _add_tasks(tasks, src, dst, qty, capacity)
                unused[src] -= qty
                deficit -= qty
                if not deficit:
                    break
    return tuple(tasks)


def _add_tasks(tasks: list[Task], src: str, dst: str, qty: int, capacity: int) -> None:
    for loaded in range(0, qty, capacity):
        tasks.append(Task(src, dst, min(capacity, qty - loaded)))


def _augment_flow(residual: dict[object, dict[object, int]], start: object, end: object) -> None:
    """Augment the feasible greedy flow, including reversals of earlier matches."""
    while True:
        parent = {start: start}
        queue = deque([start])
        while queue and end not in parent:
            node = queue.popleft()
            for successor, capacity in residual[node].items():
                if capacity > 0 and successor not in parent:
                    parent[successor] = node
                    queue.append(successor)
        if end not in parent:
            return
        path = []
        node = end
        while node != start:
            prev = parent[node]
            path.append((prev, node))
            node = prev
        qty = min(residual[src][dst] for src, dst in path)
        for src, dst in path:
            residual[src][dst] -= qty
            residual[dst][src] += qty


class Decoder:
    """Implement the 1A Evaluator contract with an immutable travel matrix."""

    def __init__(self, problem: Problem, objective: str = "km", mode: str = "known") -> None:
        if mode not in MODES:
            raise ValueError(f"Unknown planning mode: {mode}")
        closed = frozenset().union(*(e.edge_ids for e in problem.events)) if mode == "known" else frozenset()
        planning_case = problem.case if mode == "known" else {**problem.case, "events": []}
        self.problem = replace(problem, planning_closed=closed, case=planning_case,
                               events=problem.events if mode == "known" else ())
        self.problem = replace(self.problem, tasks=build_tasks(self.problem))
        self.n_tasks = len(self.problem.tasks)
        self._truck_ids = tuple(sorted(problem.trucks))
        self._starts = tuple(problem.trucks[tid].start_node_id for tid in self._truck_ids)
        self._legs = tuple((problem.stations[task.src].node_id, problem.stations[task.dst].node_id)
                           for task in self.problem.tasks)
        self._total_qty = sum(task.qty for task in self.problem.tasks)

        edges = problem.graph.edges.values()
        time_scale = tick_scale([problem.deadline, *(edge.minutes for edge in edges)])
        km_scale = tick_scale(edge.km for edge in edges)
        self._deadline = ticks(problem.deadline, time_scale) + ticks(EPS, time_scale)
        edge_ticks = {edge.id: (ticks(edge.minutes, time_scale), ticks(edge.km, km_scale))
                      for edge in edges}
        sources = set(self._starts).union(dst for _, dst in self._legs)
        approach_pairs = {(node, src) for node in sources for src, _ in self._legs}
        self._matrix = {}
        for src, dst in sorted(approach_pairs.union(self._legs)):
            path = problem.graph.shortest(src, dst, closed)
            if path is not None:
                self._matrix[src, dst] = (sum(edge_ticks[e][0] for e in path[0]),
                                          sum(edge_ticks[e][1] for e in path[0]))
        km_bound = 2 * self.n_tasks * max((km for _, km in self._matrix.values()), default=0)
        self._score = Score(objective, km_bound, self._deadline)
        self._cached_cost = lru_cache(maxsize=8192)(self._cost)

    def greedy_order(self) -> list[int]:
        return list(range(self.n_tasks))

    def _order(self, order: list[int]) -> tuple[int, ...]:
        if len(order) != self.n_tasks or any(type(index) is not int for index in order):
            raise ValueError("Order must be a complete permutation of task indices")
        if set(order) != set(range(self.n_tasks)):
            raise ValueError("Order must be a complete permutation of task indices")
        return tuple(order)

    def _assign(self, order: tuple[int, ...], plan: Plan | None = None) -> tuple[int, int, int]:
        positions = list(self._starts)
        times = [0] * len(positions)
        remaining = self._total_qty
        distance = 0
        for task_index in order:
            task = self.problem.tasks[task_index]
            src, dst = self._legs[task_index]
            delivery = self._matrix.get((src, dst))
            if delivery is None:
                continue
            best = None
            for index, position in enumerate(positions):
                approach = self._matrix.get((position, src))
                if approach is None:
                    continue
                finish = times[index] + approach[0] + delivery[0]
                candidate = (finish, approach[1] + delivery[1], index)
                if finish <= self._deadline and (best is None or candidate < best):
                    best = candidate
            if best is None:
                continue
            finish, km, index = best
            times[index], positions[index] = finish, dst
            distance += km
            remaining -= task.qty
            if plan is not None:
                plan[self._truck_ids[index]].extend((Stop(task.src, pickup=task.qty), Stop(task.dst, drop=task.qty)))
        return distance, max(times), remaining

    def decode(self, order: list[int]) -> Plan:
        plan: Plan = {tid: [] for tid in self._truck_ids}
        self._assign(self._order(order), plan)
        return plan

    def _cost(self, order: tuple[int, ...]) -> float:
        return self._score(*self._assign(order))

    def cost(self, order: list[int]) -> float:
        return self._cached_cost(self._order(order))
