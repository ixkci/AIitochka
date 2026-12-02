"""Optional distance improvements for a fixed schedule of stops."""

from collections.abc import Iterable
from itertools import chain, islice
from math import fsum

from .model import PathMap, Plan, Problem
from .state import EPS

ROUTING_POLICIES = ("fastest", "distance")


def validate_routing(routing: str, mode: str, objective: str) -> None:
    if routing not in ROUTING_POLICIES:
        raise ValueError(f"Unknown routing policy: {routing}")
    if routing == "distance" and (mode != "known" or objective != "km"):
        raise ValueError("Distance routing requires mode=known and objective=km")


def shorten_paths(problem: Problem, plan: Plan, fastest: PathMap) -> PathMap:
    """Use a shorter leg only if the fastest remaining legs still meet the deadline."""
    graph, closed = problem.graph, problem.planning_closed
    result = fastest.copy()

    def arrival(minute: float, edges: Iterable[str]) -> float:
        # Match the simulator's order of additions for deadline boundary decisions.
        for edge_id in edges:
            minute += graph.edges[edge_id].minutes
        return minute

    for tid, stops in plan.items():
        node = problem.trucks[tid].start_node_id
        legs = [fastest[tid, i] for i in range(len(stops))]
        minute = 0.0
        for index, stop in enumerate(stops):
            target = problem.stations[stop.station_id].node_id
            leg = legs[index]
            leg_km = sum(graph.edges[e].km for e in leg)
            alternative = graph.shortest_distance(node, target, closed)
            if alternative is not None and alternative[2] < leg_km:
                remaining = tuple(chain.from_iterable(islice(legs, index + 1, None)))
                deadline = problem.deadline + EPS
                if arrival(minute, chain(alternative[0], remaining)) > deadline:
                    time_budget = deadline - minute - fsum(graph.edges[e].minutes for e in remaining)
                    alternative = graph.shortest_within(node, target, closed, time_budget)
                if (alternative is not None and alternative[2] < leg_km
                        and arrival(minute, chain(alternative[0], remaining)) <= deadline):
                    result[tid, index] = leg = alternative[0]
            minute = arrival(minute, leg)
            node = target
    return result
