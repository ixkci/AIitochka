"""Finite scalar scores for the permutation solvers."""

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Iterable

OBJECTIVES = ("km", "makespan")
_EXACT_FLOAT_LIMIT = 1 << 53
Cost = float | Fraction


def tick_scale(weights: Iterable[float]) -> int:
    """Use the decimal representation of an input weight as the unit lattice."""
    places = max((-Decimal(str(weight)).as_tuple().exponent for weight in weights), default=0)
    return 10 ** max(0, places)


def ticks(value: float, scale: int) -> int:
    numerator, denominator = Decimal(str(value)).as_integer_ratio()
    return numerator * scale // denominator


@dataclass(frozen=True, slots=True)
class Score:
    """Encode a lexicographic score with an exact radix and a finite numeric value."""

    objective: str
    km_bound: int
    time_bound: int

    def __post_init__(self) -> None:
        if self.objective not in OBJECTIVES:
            raise ValueError(f"Unknown objective: {self.objective}")

    @property
    def limit(self) -> int:
        return (self.km_bound + 1) * (self.time_bound + 1)

    def __call__(self, km: int, minutes: int, remaining: int = 0) -> Cost:
        if remaining:
            rank = self.limit + remaining
        elif self.objective == "km":
            rank = km * (self.time_bound + 1) + minutes
        else:
            rank = minutes * (self.km_bound + 1) + km
        scale = self.limit + 200  # Version 2 cases contain at most 200 scooters.
        if scale <= _EXACT_FLOAT_LIMIT:
            return float(rank)
        return Fraction(rank, scale)
