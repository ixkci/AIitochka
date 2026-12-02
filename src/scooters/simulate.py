"""Replay handling and road entry events on a shared simulation clock."""

from dataclasses import dataclass
from heapq import heapify, heappop, heappush
from math import isfinite

from .decoder import MODES
from .io import from_official, official_benchmark, submitted_paths
from .model import PathMap, Plan, Problem
from .replan import replan_at
from .routing import DistanceRouter
from .state import EPS, ClosureClock, TruckState


@dataclass(slots=True)
class SimResult:
    timeline: list[dict]
    metrics: dict
    replans: list[dict]
    paths: PathMap


def timeline_from_routes(routes: list[dict]) -> list[dict]:
    """Interleave traversals and visits by their actual positions in each route."""
    events = []
    for route in routes:
        tid = route["truck_id"]
        visits = iter(route["visits"])
        visit = next(visits, None)
        traversals = route["traversals"]
        load = 0
        for index in range(len(traversals) + 1):
            while visit is not None and visit["edges_traversed"] == index:
                load = visit["load_after"]
                events.append({"type": "visit", "truck_id": tid, "station_id": visit["station_id"],
                               "t": visit["at_minute"], "pickup": visit["pickup"], "drop": visit["drop"],
                               "load_after": load})
                visit = next(visits, None)
            if index < len(traversals):
                edge = traversals[index]
                events.append({"type": "edge", "truck_id": tid, "edge_id": edge["edge_id"],
                               "t_depart": edge["depart_minute"], "t_arrive": edge["arrive_minute"],
                               "load": load})
    return sorted(events, key=lambda event: (event.get("t", event.get("t_depart")), event["truck_id"]))


def simulate(problem: Problem, plan: Plan, mode: str = "known", *, paths: PathMap | None = None,
             initial_paths: PathMap | None = None, router: DistanceRouter | None = None,
             by_distance: bool = True) -> SimResult:
    """Run our route policy, or verify fixed legs supplied in the path map."""
    if mode not in MODES:
        raise ValueError(f"Unknown planning mode: {mode}")
    fixed = paths or {}
    planned = dict(initial_paths or {})
    if set(plan) - problem.trucks.keys():
        raise ValueError("Plan contains an unknown truck")
    for stops in plan.values():
        for stop in stops:
            if stop.station_id not in problem.stations:
                raise ValueError(f"Unknown station: {stop.station_id}")
            if any(type(qty) is not int or qty < 0 for qty in (stop.pickup, stop.drop)):
                raise ValueError("Pickup and drop must be nonnegative integers")

    stock = {sid: s.available for sid, s in problem.stations.items()}
    states = {tid: TruckState(tid, truck.start_node_id, tuple(plan.get(tid, ())), truck.capacity)
              for tid, truck in problem.trucks.items()}
    queue = [(0.0, tid) for tid in states]
    heapify(queue)
    initial_closed = (frozenset().union(*(e.edge_ids for e in problem.events))
                      if mode == "known" else frozenset())
    clock = ClosureClock(problem.events)
    replans = []
    executed: PathMap = {}

    while queue:
        minute, tid = heappop(queue)
        state = states[tid]
        state.t = minute
        if state.edge_in_progress is not None:
            state.node = state.edge_in_progress.target
            state.edge_in_progress = None
        closed = initial_closed if mode == "known" else clock.closed_at(minute)

        while state.stop_index < len(state.stops):
            key = (tid, state.stop_index)
            stop = state.stops[state.stop_index]
            target = problem.stations[stop.station_id].node_id
            if state.pending is None:
                if key in fixed:
                    state.pending = fixed[key]
                elif key in planned:
                    state.pending = planned[key]
                else:
                    initial_path = (router.path(state.node, target, initial_closed, False) if router is not None
                                    else problem.graph.shortest(state.node, target, initial_closed))
                    if initial_path is None:
                        state.unserved_stops = [s.station_id for s in state.stops[state.stop_index:]]
                        break
                    state.pending = initial_path[0]

            blocked = closed.intersection(state.pending)
            if mode == "live" and key not in fixed and blocked:
                old = state.pending
                new = replan_at(problem, state, closed, router=router, planned=planned, by_distance=by_distance)
                state.reroutes.append({"at_minute": minute, "node_id": state.node, "station_id": stop.station_id,
                                       "closed_edge_ids": sorted(blocked),
                                       "new_edge_ids": list(new) if new is not None else None})
                replans.append({"t": minute, "event_at": min(clock.first_event[e] for e in blocked),
                                "truck_id": tid, "node_id": state.node, "station_id": stop.station_id,
                                "stop_index": state.stop_index, "reason": "edge closed",
                                "closed_edge_ids": sorted(blocked), "old_path": list(old),
                                "new_path": list(new) if new is not None else None})
                if new is None:
                    state.unserved_stops = [s.station_id for s in state.stops[state.stop_index:]]
                    break
                state.pending = new

            if state.pending:
                edge_id = state.pending[0]
                edge = problem.graph.edges.get(edge_id)
                if edge is None or edge.source != state.node or edge_id in closed:
                    raise ValueError(f"{tid}: invalid or closed edge {edge_id} at minute {minute:g}")
                arrival = minute + edge.minutes
                if arrival > problem.deadline + EPS:
                    raise ValueError(f"{tid}: deadline exceeded before reaching {stop.station_id}")
                state.edge_in_progress = edge
                state.pending = state.pending[1:]
                state.leg.append(edge_id)
                state.edge_ids.append(edge_id)
                state.traversals.append({"edge_id": edge_id, "depart_minute": minute, "arrive_minute": arrival})
                state.distance_km += edge.km
                heappush(queue, (arrival, tid))
                break

            if state.node != target:
                raise ValueError(f"{tid}: path does not reach {stop.station_id}")
            pickup, drop = stop.pickup, stop.drop
            sid = stop.station_id
            if drop > state.load or pickup > stock[sid] + drop:
                raise ValueError(f"{tid}: insufficient stock or load at {sid}")
            load = state.load - drop + pickup
            if load > state.capacity:
                raise ValueError(f"{tid}: capacity exceeded")
            stock[sid] += drop - pickup
            state.load = load
            state.visits.append({"station_id": sid, "at_minute": minute, "pickup": pickup, "drop": drop,
                                 "load_after": load, "edges_traversed": len(state.edge_ids)})
            executed[key] = tuple(state.leg)
            state.leg.clear()
            state.pending = None
            state.stop_index += 1

    routes = [{"truck_id": s.id, "minutes": s.t, "distance_km": s.distance_km, "load": s.load,
               "unserved_stops": s.unserved_stops, "reroutes": s.reroutes, "edge_ids": s.edge_ids,
               "traversals": s.traversals, "visits": s.visits} for s in states.values()]
    unmet = sum(max(0, s.target - stock[sid]) for sid, s in problem.stations.items())
    target_total = sum(s.target for s in problem.stations.values())
    distance = sum(s.distance_km for s in states.values())
    if not isfinite(distance):
        raise ValueError("Distance is outside the finite numeric range")
    metrics = {"complete": unmet == 0 and all(not s.unserved_stops and s.load == 0 for s in states.values()),
               "unmet_target": unmet, "target_coverage": 1 - unmet / target_total,
               "distance_km": distance, "makespan_minutes": max(s.t for s in states.values()),
               "vehicle_minutes": sum(s.t for s in states.values()), "final_stock": stock,
               "reroute_count": len(replans), "routes": routes}
    return SimResult(timeline_from_routes(routes), metrics, replans, executed)


def simulate_official(problem: Problem, solution: dict) -> SimResult:
    """Replay reference solutions with fixed and automatic legs on the live clock."""
    official_benchmark().parse_routes(solution, problem.trucks, problem.stations)
    return simulate(problem, from_official(solution), "live", paths=submitted_paths(solution))
