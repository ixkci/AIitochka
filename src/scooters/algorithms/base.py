"""Shared solver contracts, permutation moves, and search budgets."""

from __future__ import annotations

from dataclasses import dataclass
from random import Random
from time import monotonic
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from scooters.io import Plan, Problem


@dataclass
class Budget:
    """Set the cost evaluation and wall-clock limits for a search."""

    max_evals: int = 5000
    time_limit_s: float = 3.0


@dataclass
class SolveResult:
    """Return a task order or a ready-to-use plan and search statistics."""

    order: list[int] | None
    plan: Plan | None
    history: list[tuple[int, float]]
    evals: int


class Evaluator(Protocol):
    """Score and decode task permutations."""

    n_tasks: int

    def cost(self, order: list[int]) -> float:
        """Return a scalar score that preserves distance-then-makespan ordering for km."""

    def decode(self, order: list[int]) -> Plan:
        """Decode a permutation into truck routes."""

    def greedy_order(self) -> list[int]:
        """Return the starting task permutation."""


class Solver(Protocol):
    """Describe a registered algorithm."""

    name: str
    stochastic: bool

    def solve(
        self, problem: Problem, ev: Evaluator, rng: Random, budget: Budget
    ) -> SolveResult:
        """Find a task permutation or construct a plan directly."""


def random_move(order: list[int], rng: Random) -> list[int]:
    """Return a copy with a random swap, insertion, or slice reversal."""
    moved = order.copy()
    if len(moved) < 2:
        return moved

    left, right = rng.sample(range(len(moved)), 2)
    move = rng.randrange(3)
    if move == 0:
        moved[left], moved[right] = moved[right], moved[left]
    elif move == 1:
        moved.insert(right, moved.pop(left))
    else:
        start, end = sorted((left, right))
        moved[start : end + 1] = reversed(moved[start : end + 1])
    return moved


class BudgetClock:
    """Track elapsed wall time and calls to the evaluator."""

    def __init__(self, budget: Budget) -> None:
        """Start the clock with zero evaluations."""
        self.budget = budget
        self.evals = 0
        self._started = monotonic()

    def done(self) -> bool:
        """Return whether either search limit has been reached."""
        return (
            self.evals >= self.budget.max_evals
            or monotonic() - self._started >= self.budget.time_limit_s
        )

    def evaluate(self, ev: Evaluator, order: list[int]) -> float:
        """Count and perform one cost evaluation after a budget check."""
        self.evals += 1
        return ev.cost(order)
