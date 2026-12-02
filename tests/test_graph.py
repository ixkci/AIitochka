"""Test independent shortest-path metrics and directed path continuity."""

from random import Random

import pytest

from role1b_cases import benchmark_case, road
from scooters.graph import Graph
from scooters.io import official_benchmark


def test_200_seeded_paths_match_official_metrics():
    rng = Random(2026)
    cases = [benchmark_case(f"{level}_{period}_s11") for level in ("easy", "medium", "hard")
             for period in ("morning", "daytime", "evening", "night")]
    official = official_benchmark()
    graphs = [(Graph(case), official.RoadGraph(case)) for case in cases]
    for index in range(200):
        graph, oracle = graphs[index % len(graphs)]
        start, end = rng.choices(sorted(graph.nodes), k=2)
        closed = frozenset(rng.sample(sorted(graph.edges), k=index % 4))
        actual = graph.shortest(start, end, closed)
        expected = oracle.path(start, end, closed)
        if expected is None:
            assert actual is None
            continue
        assert actual is not None
        edge_ids, time, distance = actual
        assert (time, distance) == pytest.approx(expected[1:], abs=1e-10)
        current = start
        for edge_id in edge_ids:
            edge = graph.edges[edge_id]
            assert edge_id not in closed and edge.source == current
            current = edge.target
        assert current == end


def test_exhaustive_simple_paths_and_missing_or_inadmissible_coordinates():
    edges = [road("long_fast", "A", "C", 3, 10), road("ab", "A", "B", 1, 2),
             road("bc", "B", "C", 2, 1), road("ad", "A", "D", 2, 0.5),
             road("dc", "D", "C", 3, 0.5), road("ba", "B", "A", 1, 2)]
    graph = Graph({"period": "morning", "edges": edges, "nodes": [
        {"id": "A", "x_km": 0, "y_km": 0}, {"id": "B", "x_km": 100, "y_km": 0},
        {"id": "C", "x_km": 0, "y_km": 1}, {"id": "D"}]})

    def paths(src, dst, seen, closed):
        if src == dst:
            yield (0, 0)
            return
        for edge in edges:
            if edge["from"] == src and edge["to"] not in seen and edge["id"] not in closed:
                for time, distance in paths(edge["to"], dst, seen | {src}, closed):
                    yield time + edge["travel_minutes"]["morning"], distance + edge["distance_km"]

    for src in graph.nodes:
        for dst in graph.nodes:
            for closed in (frozenset(), frozenset({"bc"}), frozenset({"bc", "dc", "long_fast"})):
                available = list(paths(src, dst, {src}, closed))
                exact = min(available, default=None)
                result = graph.shortest(src, dst, closed)
                assert (result[1:] if result else None) == exact
                for limit in (0, 3, 5, 10):
                    constrained = graph.shortest_within(src, dst, closed, limit)
                    exact_bounded = min((pair for pair in available if pair[0] <= limit),
                                        key=lambda pair: pair[::-1], default=None)
                    assert (constrained[1:] if constrained else None) == exact_bounded
    assert graph.shortest("A", "C") == (("ab", "bc"), 3, 3)
    assert graph.shortest("A", "C", {"bc"}) == (("long_fast",), 3, 10)
    assert graph.shortest("C", "A") is None
    assert graph.shortest("A", "A") == ((), 0, 0)
