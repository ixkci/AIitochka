"""Genetic search over task permutations using PMX and elitism."""

from __future__ import annotations

from random import Random
from typing import TYPE_CHECKING

from .base import Budget, BudgetClock, Evaluator, SolveResult

if TYPE_CHECKING:
    from scooters.io import Problem


def _pmx(first: list[int], second: list[int], rng: Random) -> list[int]:
    """Copy a slice from the first parent and repair conflicts in the second."""
    left, right = sorted(rng.sample(range(len(first)), 2))
    right += 1
    mapping = dict(zip(first[left:right], second[left:right]))
    child = second.copy()
    child[left:right] = first[left:right]
    for index, task in enumerate(second):
        if left <= index < right:
            continue
        while task in mapping:
            task = mapping[task]
        child[index] = task
    return child


class Genetic:
    """Evolve permutations with tournament selection and two elites."""

    name = "genetic"
    stochastic = True

    def solve(
        self, problem: Problem, ev: Evaluator, rng: Random, budget: Budget
    ) -> SolveResult:
        """Evolve a population seeded with the greedy order and retain its best."""
        clock = BudgetClock(budget)
        best = ev.greedy_order()
        if clock.done():
            return SolveResult(best, None, [], clock.evals)

        best_cost = clock.evaluate(ev, best)
        history = [(0, best_cost)]
        tasks = range(ev.n_tasks)
        parents: list[tuple[float, list[int]]] = []
        population = [(best_cost, best)]

        while ev.n_tasks > 1 and not clock.done():
            if parents:
                _, first = min(rng.sample(parents, 3), key=lambda member: member[0])
                if rng.random() < 0.9:
                    _, second = min(rng.sample(parents, 3), key=lambda member: member[0])
                    candidate = _pmx(first, second, rng)
                else:
                    candidate = first.copy()
                if rng.random() < 0.2:
                    left, right = rng.sample(tasks, 2)
                    candidate[left], candidate[right] = candidate[right], candidate[left]
            else:
                candidate = rng.sample(tasks, ev.n_tasks)

            if clock.done():
                break
            cost = clock.evaluate(ev, candidate)
            population.append((cost, candidate))
            if cost < best_cost:
                best, best_cost = candidate, cost
                history.append((clock.evals, best_cost))

            if len(population) == 40:
                if history[-1][0] != clock.evals:
                    history.append((clock.evals, best_cost))
                if clock.done():
                    break
                parents = population
                population = sorted(parents, key=lambda member: member[0])[:2]

        return SolveResult(best, None, history, clock.evals)
