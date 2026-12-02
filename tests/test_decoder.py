"""Test task accounting, scoring and the search space using official replay."""

from collections import Counter
from itertools import permutations
from math import isfinite
from random import Random

import pytest

from role1b_cases import benchmark_case, road, small_case, station
from scooters.algorithms import ALGOS
from scooters.algorithms.base import Budget
from scooters.decoder import Decoder
from scooters.io import case_from_dict, official_benchmark, to_official
from scooters.objective import Score
from scooters.simulate import simulate


def replay(problem, decoder, order):
    plan = decoder.decode(order)
    planned = decoder.router.plan_paths(problem, plan, decoder.problem.planning_closed, by_distance=decoder.by_distance)
    paths = simulate(problem, plan, initial_paths=planned).paths
    return official_benchmark().evaluate(problem.case, to_official(plan, paths, problem.trucks))


@pytest.mark.parametrize("case_id,n_tasks", [("edge_balanced", 0), ("edge_single_transfer", 1),
                                             ("edge_capacity_multiple_trips", 2)])
def test_small_permutations_preserve_stock_and_capacity(case_id, n_tasks):
    problem = case_from_dict(benchmark_case(case_id))
    decoder = Decoder(problem)
    tasks = decoder.problem.tasks
    assert len(tasks) == decoder.n_tasks == n_tasks
    picked, dropped = Counter(), Counter()
    for task in tasks:
        assert 1 <= task.qty <= 10
        picked[task.src] += task.qty
        dropped[task.dst] += task.qty
    assert picked == {sid: s.delta for sid, s in problem.stations.items() if s.delta > 0}
    assert dropped == {sid: -s.delta for sid, s in problem.stations.items() if s.delta < 0}
    assert sum(picked.values()) * 2 == sum(abs(s.delta) for s in problem.stations.values())
    for order in permutations(decoder.greedy_order()):
        metrics = replay(problem, decoder, list(order))
        assert metrics["complete"] and metrics["unmet_target"] == 0
        assert metrics["final_stock"] == {sid: s.target for sid, s in problem.stations.items()}
        assert all(visit["load_after"] <= 10 for route in metrics["routes"] for visit in route["visits"])
    if not tasks:
        assert decoder.cost([]) == 0


@pytest.mark.parametrize("objective", ["km", "makespan"])
def test_exhaustive_ordering_and_bounded_heuristics(objective):
    case = small_case("ABCD", [road(a + b, a, b, t, d) for a, b, t, d in (
        ("A", "B", 14, 1), ("B", "A", 20, 2), ("C", "D", 7, 3), ("D", "C", 16, 5),
        ("A", "D", 10, 4), ("B", "C", 8, 6), ("C", "B", 5, 5), ("D", "A", 12, 4))],
        [station("a", "A", 14, 0), station("b", "B", 0, 14), station("c", "C", 14, 0),
         station("d", "D", 122, 136)], starts=("A", "A"))
    problem = case_from_dict(case)
    decoder = Decoder(problem, objective)
    assert decoder.n_tasks == 4
    candidates = []
    for permutation in permutations(decoder.greedy_order()):
        order = list(permutation)
        metrics = replay(problem, decoder, order)
        assert metrics["complete"]
        key = (metrics["distance_km"], metrics["makespan_minutes"])
        candidates.append((decoder.cost(order), key if objective == "km" else key[::-1]))
    assert len({key for _, key in candidates}) > 1
    assert [key for _, key in sorted(candidates)] == sorted(key for _, key in candidates)
    assert len({score for score, _ in candidates}) == len({key for _, key in candidates})
    optimum = min(score for score, _ in candidates)
    for name in ("hill_climber", "simulated_annealing", "genetic"):
        result = ALGOS[name].solve(decoder.problem, decoder, Random(8), Budget(300, 30))
        assert optimum <= decoder.cost(result.order) <= decoder.cost(decoder.greedy_order())


def test_seeded_orders_repeat_and_mutating_plan_does_not_change_decode():
    case = benchmark_case("hard_daytime_s11")
    problem = case_from_dict(case)
    decoder = Decoder(problem)
    rng = Random(481)
    for _ in range(16):
        order = rng.sample(decoder.greedy_order(), decoder.n_tasks)
        before = order.copy()
        plan = decoder.decode(order)
        assert replay(problem, decoder, order)["complete"]
        assert decoder.cost(order) == decoder.cost(before)
        plan.clear()
        assert decoder.decode(order) and order == before and case == problem.case
        assert case is not problem.case
    for invalid in ([], [0] * decoder.n_tasks, [-1] + decoder.greedy_order()[1:],
                    [False] + decoder.greedy_order()[1:]):
        with pytest.raises(ValueError, match="permutation"):
            decoder.cost(invalid)


@pytest.mark.parametrize("edges,deadline", [([], 180), ([road("ab", "A", "B", 3, 1)], 2)])
def test_unreachable_or_late_task_is_penalized_and_not_exported(edges, deadline):
    problem = case_from_dict(small_case("AB", edges, [station("a", "A", 150, 140), station("b", "B", 0, 10)],
                                       deadline=deadline))
    decoder = Decoder(problem)
    score = decoder.cost([0])
    assert isfinite(score) and score > decoder._score(0, 0)
    assert decoder.decode([0]) == {"v0": [], "v1": []}
    assert not replay(problem, decoder, [0])["complete"]


@pytest.mark.parametrize("extra_roads", [[], [road("cd", "C", "D", 7, 1)]])
def test_pairing_reassigns_a_flexible_source_to_serve_the_constrained_receiver(extra_roads):
    problem = case_from_dict(small_case(
        "ABCD", [road("ab", "A", "B", 1, 1), road("ad", "A", "D", 2, 2),
                 road("cb", "C", "B", 2, 2), *extra_roads],
        [station("a", "A", 8, 0), station("b", "B", 0, 10), station("c", "C", 10, 0),
         station("d", "D", 132, 140)], starts=("A", "C"), deadline=4,
    ))
    decoder = Decoder(problem)
    assert {(task.src, task.dst, task.qty) for task in decoder.problem.tasks} == {("a", "d", 8), ("c", "b", 10)}
    for order in permutations(decoder.greedy_order()):
        metrics = replay(problem, decoder, list(order))
        assert metrics["complete"] and metrics["unmet_target"] == 0
        assert (metrics["distance_km"], metrics["makespan_minutes"]) == (4, 2)


def test_min_cost_pairing_avoids_expensive_match_left_by_receiver_order():
    problem = case_from_dict(small_case(
        "ABCD", [road("ab", "A", "B", 1, 1), road("ad", "A", "D", 4, 2),
                 road("cb", "C", "B", 4, 2), road("cd", "C", "D", 1, 100)],
        [station("a", "A", 10, 0), station("b", "B", 0, 10), station("c", "C", 10, 0),
         station("d", "D", 130, 140)], starts=("A", "C"),
    ))
    decoder = Decoder(problem)
    assert {(task.src, task.dst) for task in decoder.problem.tasks} == {("a", "d"), ("c", "b")}
    metrics = replay(problem, decoder, decoder.greedy_order())
    assert metrics["complete"] and metrics["distance_km"] == 4
    fastest = Decoder(problem, routing="fastest")
    assert replay(problem, fastest, fastest.greedy_order())["distance_km"] == 101


@pytest.mark.parametrize("fast_distance,winner", [(9, "v1"), (1, "v0")])
def test_decoder_assigns_by_incremental_distance_then_fleet_finish(fast_distance, winner):
    problem = case_from_dict(small_case(
        "ABSD", [road("as", "A", "S", 1, fast_distance), road("bs", "B", "S", 3, 1),
                 road("sd", "S", "D", 2, 2)],
        [station("s", "S", 10, 0), station("d", "D", 140, 150)], starts=("A", "B"),
    ))
    decoder = Decoder(problem)
    assert {tid for tid, stops in decoder.decode([0]).items() if stops} == {winner}
    metrics = replay(problem, decoder, [0])
    assert metrics["complete"] and metrics["distance_km"] == 3


def test_radix_preserves_primary_metric_and_infeasibility_priority():
    km = Score("km", km_bound=20_000, time_bound=18_000)
    time = Score("makespan", km_bound=20_000, time_bound=18_000)
    assert 10 + 0.001 * 100 > 10.01 + 0.001 * 10
    assert km(1000, 10000) < km(1001, 1000)
    assert km(1000, 10000) > km(1000, 1000)
    assert time(1000, 10000) > time(1001, 1000)
    assert time(1000, 10000) < time(1001, 10000)
    assert km(20_000, 18_000) < km(0, 0, remaining=1)
    large = 10**400
    wide = Score("km", large, large)
    assert 0 < wide(large, 0) < wide(0, 0, 1)
    assert isfinite(wide(0, 0, 200))
    assert float(wide(large - 1, large)) == float(wide(large, 0))
    assert wide(large - 1, large) < wide(large, 0)
    assert wide(large, 0) < wide(large, 1)
