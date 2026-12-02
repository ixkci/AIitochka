"""Turn an order of fixed pickup-delivery tasks into feasible truck prefixes."""

from collections import deque
from dataclasses import replace
from functools import lru_cache
from heapq import heappop, heappush
from itertools import count
from math import inf

from .model import Plan, Problem, Stop, Task
from .objective import Cost, Score
from .routing import DistanceRouter, resolve_routing
from .state import EPS

MODES = ("known", "live")


def build_tasks(problem: Problem, router: DistanceRouter | None = None) -> tuple[Task, ...]:
    """Maximize reachable volume, with minimum loaded-distance flow when requested."""
    supply = {sid: s.delta for sid, s in problem.stations.items() if s.delta > 0}
    receivers = {sid: -delta for delta, sid in sorted((s.delta, s.id) for s in problem.stations.values()
                                                    if s.delta < 0)}
    if not supply:
        return ()

    graph, closed = problem.graph, problem.planning_closed
    origins = sorted({truck.start_node_id for truck in problem.trucks.values()})
    source_nodes = {src: problem.stations[src].node_id for src in supply}
    def fastest(src: str, dst: str):
        if router is not None:
            return router.path(src, dst, closed, False)
        if problem.planning_router is not None:
            return problem.planning_router.measured_path(src, dst, closed, False)
        return graph.shortest(src, dst, closed)

    approach = {src: min((path[1] for origin in origins if (path := fastest(origin, node)) is not None),
                         default=inf) for src, node in source_nodes.items()}
    candidates = {}
    prices = {}
    for dst in receivers:
        target = problem.stations[dst].node_id
        ranked = []
        for src, node in source_nodes.items():
            if router is None:
                path = fastest(node, target)
                if path is not None and approach[src] + path[1] <= problem.deadline + EPS:
                    ranked.append((path[2], path[1], src))
            elif approach[src] != inf:
                route = router.route((node, target), closed, router.deadline - approach[src])
                if route is not None:
                    ranked.append((route.km, route.minutes, src))
                    prices[src, dst] = route.km
        candidates[dst] = [src for _, _, src in sorted(ranked)]

    start, end = object(), object()
    residual = {start: dict(sorted(supply.items())), end: {}}
    residual.update({src: {start: 0} for src in supply})
    residual.update({dst: {end: demand} for dst, demand in receivers.items()})
    residual[end].update(dict.fromkeys(receivers, 0))
    for dst, sources in candidates.items():
        for src in sources:
            limit = min(supply[src], receivers[dst])
            qty = min(residual[start][src], residual[dst][end], limit) if router is None else 0
            residual[src][dst], residual[dst][src] = limit - qty, qty
            residual[start][src] -= qty
            residual[src][start] += qty
            residual[dst][end] -= qty
            residual[end][dst] += qty
    if any(residual[start].values()):
        _augment_flow(residual, start, end, prices if router is not None else None)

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


def _augment_flow(residual: dict[object, dict[object, int]], start: object, end: object,
                  prices: dict[tuple[object, object], int] | None) -> None:
    """Augment through residual arcs, using reduced costs for the min-cost flow."""
    if prices is not None:
        prices = {**prices, **{(dst, src): -km for (src, dst), km in prices.items()}}
    potential = dict.fromkeys(residual, 0)
    while True:
        parent = {start: start}
        if prices is None:
            queue = deque([start])
            while queue and end not in parent:
                node = queue.popleft()
                for successor, capacity in residual[node].items():
                    if capacity > 0 and successor not in parent:
                        parent[successor] = node
                        queue.append(successor)
        else:
            serial = count()
            pending = [(0, next(serial), start)]
            distances = {start: 0}
            while pending:
                distance, _, node = heappop(pending)
                if distances[node] != distance:
                    continue
                for successor, capacity in residual[node].items():
                    if capacity <= 0:
                        continue
                    cost = prices.get((node, successor), 0) + potential[node] - potential[successor]
                    candidate = distance + cost
                    if candidate < distances.get(successor, inf):
                        distances[successor] = candidate
                        parent[successor] = node
                        heappush(pending, (candidate, next(serial), successor))
            for node, distance in distances.items():
                potential[node] += distance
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

    def __init__(self, problem: Problem, objective: str = "km", mode: str = "known", *, routing: str = "auto",
                 prepare_tasks: bool = True, pathfinding: str = "astar") -> None:
        if mode not in MODES:
            raise ValueError(f"Unknown planning mode: {mode}")
        closed = frozenset().union(*(e.edge_ids for e in problem.events)) if mode == "known" else frozenset()
        planning_case = problem.case if mode == "known" else {**problem.case, "events": []}
        self.router = DistanceRouter(problem.graph, problem.deadline, pathfinding=pathfinding)
        self.problem = replace(problem, planning_closed=closed, case=planning_case, planning_router=self.router,
                               events=problem.events if mode == "known" else ())
        self._closed = closed
        self.by_distance = resolve_routing(routing, objective) == "distance"
        self._deadline = self.router.deadline
        self._truck_ids = tuple(sorted(problem.trucks))
        self._starts = tuple(problem.trucks[tid].start_node_id for tid in self._truck_ids)
        self._total_qty = sum(max(0, station.delta) for station in problem.stations.values())
        starts = set(self._starts)
        pairs = set()
        if prepare_tasks:
            sources = {station.node_id for station in problem.stations.values() if station.delta > 0}
            sinks = {station.node_id for station in problem.stations.values() if station.delta < 0}
            pairs = {(a, b) for a in starts | sinks for b in sources} | {(a, b) for a in sources for b in sinks}
        self._fast = self._build_matrix(pairs, False)
        self._cheap = self._build_matrix(pairs, True) if self.by_distance else self._fast
        original = build_tasks(self.problem) if prepare_tasks else ()
        self._set_tasks(original)
        if self.by_distance and original:
            alternative = build_tasks(self.problem, self.router)
            if alternative != original:
                original_score = self._quality(self._assign(tuple(range(self.n_tasks))))
                self._set_tasks(alternative)
                if original_score < self._quality(self._assign(tuple(range(self.n_tasks)))):
                    self._set_tasks(original)
        km_bound = 2 * self.n_tasks * self.router.max_leg_km
        self._score = Score(objective, km_bound, self._deadline)
        self._cached_cost = lru_cache(maxsize=8192)(self._cost)

    def _build_matrix(self, pairs: set[tuple[str, str]], distance: bool) -> dict:
        return {pair: path[1:] for pair in sorted(pairs)
                if (path := self.router.path(*pair, self._closed, distance)) is not None}

    def _set_tasks(self, tasks: tuple[Task, ...]) -> None:
        self.problem = replace(self.problem, tasks=tasks)
        self.n_tasks = len(tasks)
        stations = self.problem.stations
        self._legs = tuple((stations[task.src].node_id, stations[task.dst].node_id) for task in tasks)

    @staticmethod
    def _quality(metrics: tuple[int, int, int]) -> tuple[int, int, int]:
        distance, makespan, remaining = metrics
        return remaining, distance, makespan

    def greedy_order(self) -> list[int]:
        return list(range(self.n_tasks))

    def _order(self, order: list[int]) -> tuple[int, ...]:
        if len(order) != self.n_tasks or any(type(index) is not int for index in order):
            raise ValueError("Order must be a complete permutation of task indices")
        if set(order) != set(range(self.n_tasks)):
            raise ValueError("Order must be a complete permutation of task indices")
        return tuple(order)

    def _assign(self, order: tuple[int, ...], plan: Plan | None = None) -> tuple[int, int, int]:
        primary = self._dispatch(order, plan, distance_priority=self.by_distance)
        if self.by_distance and len(order) > 1:
            alternate = {tid: [] for tid in self._truck_ids} if plan is not None else None
            backup = self._dispatch(order, alternate, distance_priority=False)
            if self._quality(backup) < self._quality(primary):
                if plan is not None:
                    plan.update(alternate)
                return backup
        return primary

    def _dispatch(self, order: tuple[int, ...], plan: Plan | None, distance_priority: bool) -> tuple[int, int, int]:
        positions = list(self._starts)
        times = [0] * len(positions)
        lengths = [0] * len(positions)
        fast_times = [0] * len(positions)
        cheap_times = [0] * len(positions)
        cheap_km = [0] * len(positions)
        sequences = [[start] for start in self._starts]
        remaining = self._total_qty
        for task_index in order:
            task = self.problem.tasks[task_index]
            src, dst = self._legs[task_index]
            delivery = self._fast.get((src, dst))
            if delivery is None:
                continue
            best_key = None
            best = None
            cheap_delivery = self._cheap[src, dst]
            global_finish = max(times)
            for index, position in enumerate(positions):
                approach = self._fast.get((position, src))
                if approach is None:
                    continue
                earliest = fast_times[index] + approach[0] + delivery[0]
                if earliest > self._deadline:
                    continue
                cheap_approach = self._cheap[position, src]
                cheap_finish = cheap_times[index] + cheap_approach[0] + cheap_delivery[0]
                cheap_length = cheap_km[index] + cheap_approach[1] + cheap_delivery[1]
                if cheap_finish <= self._deadline:
                    finish, km = cheap_finish, cheap_length
                else:
                    route = self.router.route((*sequences[index], src, dst), self._closed, self._deadline)
                    if route is None:
                        continue
                    finish, km = route.minutes, route.km
                increment = km - lengths[index]
                makespan = max(global_finish, finish)
                if distance_priority and finish < times[index] == global_finish:
                    makespan = max(finish, max(times[:index] + times[index + 1:], default=0))
                key = (increment, makespan, index) if distance_priority else (earliest, increment, index)
                if best_key is None or key < best_key:
                    best_key = key
                    best = (index, earliest, cheap_finish, cheap_length, finish, km)
            if best is None:
                continue
            index, earliest, cheap_finish, cheap_length, finish, km = best
            times[index], positions[index] = finish, dst
            lengths[index] = km
            fast_times[index], cheap_times[index], cheap_km[index] = earliest, cheap_finish, cheap_length
            sequences[index].extend((src, dst))
            remaining -= task.qty
            if plan is not None:
                plan[self._truck_ids[index]].extend((Stop(task.src, pickup=task.qty), Stop(task.dst, drop=task.qty)))
        return sum(lengths), max(times), remaining

    def decode(self, order: list[int]) -> Plan:
        plan: Plan = {tid: [] for tid in self._truck_ids}
        self._assign(self._order(order), plan)
        return plan

    def _cost(self, order: tuple[int, ...]) -> Cost:
        return self._score(*self._assign(order))

    def cost(self, order: list[int]) -> Cost:
        return self._cached_cost(self._order(order))
