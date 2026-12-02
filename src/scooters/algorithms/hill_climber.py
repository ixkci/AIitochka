"""First-improvement hill climbing with perturbed restarts."""

from __future__ import annotations

from random import Random
from typing import TYPE_CHECKING

from .base import Budget, BudgetClock, Evaluator, SolveResult, random_move

if TYPE_CHECKING:
    from scooters.io import Problem


class HillClimber:
    """Search neighboring permutations and restart after stagnation."""

    name = "hill_climber"
    stochastic = True

    def solve(
        self, problem: Problem, ev: Evaluator, rng: Random, budget: Budget
    ) -> SolveResult:
        """Return the best order encountered, starting at the greedy order."""
        clock = BudgetClock(budget)
        best = ev.greedy_order()
        if clock.done():
            return SolveResult(best, None, [], clock.evals)

        best_cost = clock.evaluate(ev, best)
        history = [(0, best_cost)]
        current, current_cost = best, best_cost
        stale_evals = 0
        restart_after = ev.n_tasks * 5

        while ev.n_tasks > 1 and not clock.done():
            restarting = stale_evals >= restart_after
            if restarting:
                candidate = best.copy()
                for _ in range(max(2, ev.n_tasks // 10)):
                    left, right = rng.sample(range(ev.n_tasks), 2)
                    candidate[left], candidate[right] = candidate[right], candidate[left]
            else:
                candidate = random_move(current, rng)

            if clock.done():
                break
            cost = clock.evaluate(ev, candidate)
            if restarting or cost < current_cost:
                current, current_cost = candidate, cost
                stale_evals = 0
            else:
                stale_evals += 1

            if cost < best_cost:
                best, best_cost = candidate, cost
                history.append((clock.evals, best_cost))

        return SolveResult(best, None, history, clock.evals)
