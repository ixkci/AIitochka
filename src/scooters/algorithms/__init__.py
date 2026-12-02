"""Registry of available scooter redistribution algorithms."""

from __future__ import annotations

from .base import Solver
from .genetic import Genetic
from .hill_climber import HillClimber
from .nearest import Nearest
from .official_greedy import OfficialGreedy
from .simulated_annealing import SimulatedAnnealing

ALGOS: dict[str, Solver] = {
    "official_greedy": OfficialGreedy(),
    "nearest": Nearest(),
    "hill_climber": HillClimber(),
    "simulated_annealing": SimulatedAnnealing(),
    "genetic": Genetic(),
}
