"""Simulated annealing with a geometric cooling schedule."""

from __future__ import annotations

from math import exp
from random import Random
from typing import TYPE_CHECKING

from .base import Budget, BudgetClock, Evaluator, SolveResult, random_move

if TYPE_CHECKING:
    from scooters.io import Problem


class SimulatedAnnealing:
    """Explore neighboring permutations while decreasing acceptance of worse moves."""

    name = "simulated_annealing"
    stochastic = True

    def solve(
        self, problem: Problem, ev: Evaluator, rng: Random, budget: Budget
    ) -> SolveResult:
        """Anneal from the greedy order and retain the lowest-cost order seen."""
        clock = BudgetClock(budget)
        best = ev.greedy_order()
        if clock.done():
            return SolveResult(best, None, [], clock.evals)

        best_cost = clock.evaluate(ev, best)
        history = [(0, best_cost)]
        current, current_cost = best, best_cost
        initial_temperature = 0.05 * best_cost
        # The fixed ratio also works for a zero or infinite starting cost.
        temperature_ratio = 1e-3

        while ev.n_tasks > 1 and not clock.done():
            candidate = random_move(current, rng)
            if clock.done():
                break
            cost = clock.evaluate(ev, candidate)
            temperature = initial_temperature * temperature_ratio ** (clock.evals / budget.max_evals)
            if cost <= current_cost or (
                temperature > 0 and rng.random() < exp(-(cost - current_cost) / temperature)
            ):
                current, current_cost = candidate, cost

            if cost < best_cost:
                best, best_cost = candidate, cost
                history.append((clock.evals, best_cost))

        return SolveResult(best, None, history, clock.evals)
