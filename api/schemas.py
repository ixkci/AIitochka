"""Request and comparison schemas shared by the API endpoints."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from scooters.routing import resolve_routing

Objective = Literal["km", "makespan"]
Mode = Literal["known", "live"]
Routing = Literal["auto", "fastest", "distance"]
Pathfinding = Literal["astar", "dijkstra"]
Algorithm = Literal["official_greedy", "nearest", "hill_climber", "simulated_annealing", "genetic"]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class ClosureRequest(RequestModel):
    at_minute: float = Field(gt=0, strict=True)
    edge_ids: list[str] = Field(min_length=1)


class PlanningRequest(RequestModel):
    objective: Objective = "km"
    mode: Mode = "known"
    routing: Routing = "auto"
    pathfinding: Pathfinding = "astar"
    user_events: list[ClosureRequest] = Field(default_factory=list)

    @model_validator(mode="after")
    def routing_supported(self):
        resolve_routing(self.routing, self.objective)
        return self


class RunRequest(PlanningRequest):
    case_id: str | None = None
    case: dict | None = None
    algo: Algorithm = "official_greedy"
    seed: StrictInt = 0

    @model_validator(mode="after")
    def one_case(self):
        if (self.case_id is None) == (self.case is None):
            raise ValueError("Provide exactly one of case_id or case")
        return self


class CompareRequest(PlanningRequest):
    case_id: str
    algos: list[Algorithm] = Field(min_length=1)
    seeds: list[StrictInt] = Field(default_factory=lambda: [0], min_length=1)


class CheckRequest(RequestModel):
    case_id: str
    solution: dict


class CompareRow(BaseModel):
    case_id: str
    algo: Algorithm
    seed: int
    objective: Objective
    mode: Mode
    routing: Routing
    pathfinding: Pathfinding
    status: Literal["ok", "error"]
    runtime_ms: float
    complete: bool | None = None
    unmet_target: int | None = None
    target_coverage: float | None = None
    makespan_minutes: float | None = None
    distance_km: float | None = None
    vehicle_minutes: float | None = None
    reroute_count: int | None = None
    replan_count: int
    error: str | None = None
