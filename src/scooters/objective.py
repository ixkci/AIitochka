"""Finite scalar scores for the permutation solvers."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

OBJECTIVES = ("km", "makespan")
_EXACT_FLOAT_LIMIT = 1 << 53
_COMPACT_LIMIT = (1 << 26) - 1


def tick_scale(weights: Iterable[float]) -> int:
    """Use the decimal representation of an input weight as the unit lattice."""
    places = max((-Decimal(str(weight)).as_tuple().exponent for weight in weights), default=0)
    return 10 ** max(0, places)


def ticks(value: float, scale: int) -> int:
    numerator, denominator = Decimal(str(value)).as_integer_ratio()
    return numerator * scale // denominator


@dataclass(frozen=True, slots=True)
class Score:
    """Encode feasible pairs in one binary64 number using a bounded radix."""

    objective: str
    km_bound: int
    time_bound: int

    def __post_init__(self) -> None:
        if self.objective not in OBJECTIVES:
            raise ValueError(f"Unknown objective: {self.objective}")

    @property
    def compact(self) -> bool:
        return (self.km_bound + 1) * (self.time_bound + 1) > _EXACT_FLOAT_LIMIT - 512

    def __call__(self, km: int, minutes: int, remaining: int = 0) -> float:
        km_bound, time_bound = self.km_bound, self.time_bound
        if self.compact:
            km_factor = max(1, (km_bound + _COMPACT_LIMIT - 1) // _COMPACT_LIMIT)
            time_factor = max(1, (time_bound + _COMPACT_LIMIT - 1) // _COMPACT_LIMIT)
            km, km_bound = km // km_factor, km_bound // km_factor
            minutes, time_bound = minutes // time_factor, time_bound // time_factor
        if remaining:
            return float((km_bound + 1) * (time_bound + 1) + remaining)
        if self.objective == "km":
            return float(km * (time_bound + 1) + minutes)
        return float(minutes * (km_bound + 1) + km)
