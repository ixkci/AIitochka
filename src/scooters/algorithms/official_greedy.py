"""Adapter for the benchmark's greedy solver."""

from __future__ import annotations

from random import Random
from typing import TYPE_CHECKING

from .base import Budget, Evaluator, SolveResult

if TYPE_CHECKING:
    from scooters.io import Problem


class OfficialGreedy:
    """Return the plan produced by the official greedy baseline."""

    name = "official_greedy"
    stochastic = False

    def solve(
        self, problem: Problem, ev: Evaluator, rng: Random, budget: Budget
    ) -> SolveResult:
        """Delegate route construction and convert the result to a plan."""
        from benchmark import greedy
        from scooters.io import from_official

        plan = from_official(greedy(problem.case))
        return SolveResult(order=None, plan=plan, history=[], evals=0)
