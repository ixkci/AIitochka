"""Build four deterministic benchmark-v2 cases for the Innopolis demo."""

import argparse
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from random import Random

from scooters.io import official_benchmark, read_json, save_json

from . import CASE_DIR, PERIODS

SPEEDS = dict(zip(PERIODS, (24, 32, 22, 37), strict=True))
WINDOWS = dict(zip(PERIODS, (180, 420, 300, 540), strict=True))
KINDS = ("residential", "transit", "business", "leisure")
PROFILE = {
    period: dict(zip(KINDS, weights, strict=True))
    for period, weights in zip(PERIODS, ((6, 4, 1, 1), (1, 2, 6, 5), (2, 6, 4, 6), (6, 1, 1, 1)), strict=True)
}


def distribute(zones: list[dict], fleet: int, period: str) -> dict[str, int]:
    weights = {zone["id"]: Fraction(str(zone["size"])) * PROFILE[period][zone["kind"]] for zone in zones}
    total = sum(weights.values())
    quotas = {key: fleet * weight / total for key, weight in weights.items()}
    shares = {key: int(quota) for key, quota in quotas.items()}
    leftovers = fleet - sum(shares.values())
    for key in sorted(quotas, key=lambda zone: (shares[zone] - quotas[zone], zone))[:leftovers]:
        shares[key] += 1
    return shares


def redundant_roads(nodes: list[dict], roads: list[dict]) -> list[tuple[str, str]]:
    road_pairs = sorted(tuple(sorted((road["a"], road["b"]))) for road in roads)
    redundant = []
    for closed in road_pairs:
        adjacency = defaultdict(list)
        for a, b in road_pairs:
            if (a, b) != closed:
                adjacency[a].append(b)
                adjacency[b].append(a)
        start = nodes[0]["id"]
        seen, queue = {start}, [start]
        while queue:
            for other in adjacency[queue.pop()]:
                if other not in seen:
                    seen.add(other)
                    queue.append(other)
        if len(seen) == len(nodes):
            redundant.append(closed)
    if not redundant:
        raise ValueError("No road can be closed while keeping the demo map connected")
    return redundant


def build_cases(layout: dict) -> list[dict]:
    nodes, roads, zones = (layout[key] for key in ("nodes", "roads", "zones"))
    profiles = {period: distribute(zones, layout["fleet"], period) for period in PERIODS}
    closures = redundant_roads(nodes, roads)
    edges = []
    for road in roads:
        for src, dst in ((road["a"], road["b"]), (road["b"], road["a"])):
            edge_id = f"{src}_{dst}"
            traffic = Random(f"innopolis:{edge_id}").uniform(0.85, 1.35)
            edges.append({"id": edge_id, "from": src, "to": dst, "distance_km": road["km"],
                          "travel_minutes": {period: round(60 * road["km"] / speed * traffic, 2)
                                             for period, speed in SPEEDS.items()}})
    cases = []
    benchmark = official_benchmark()
    for index, period in enumerate(PERIODS):
        next_period = PERIODS[(index + 1) % len(PERIODS)]
        stations = [{key: zone[key] for key in ("id", "node_id", "kind", "name")}
                    | {"available": profiles[period][zone["id"]], "target": profiles[next_period][zone["id"]]}
                    for zone in zones]
        a, b = closures[index * len(closures) // len(PERIODS)]
        case = {"version": 2, "id": f"innopolis_{period}", "difficulty": "city", "period": period,
                "day_type": "weekday", "deadline_minutes": WINDOWS[period], "synthetic": True,
                "distance_model": "weighted_graph", "nodes": nodes, "edges": edges, "stations": stations,
                "trucks": [{**truck, "capacity": 10, "initial_load": 0} for truck in layout["trucks"]],
                "events": [{"at_minute": 2, "edge_ids": [f"{a}_{b}", f"{b}_{a}"]}]}
        benchmark.validate_case(case)
        cases.append(case)
    return cases


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=CASE_DIR)
    args = parser.parse_args(argv)
    layout = read_json(CASE_DIR.parent / "zones.json")
    args.out.mkdir(parents=True, exist_ok=True)
    for case in build_cases(layout):
        save_json(case, args.out / f"{case['id']}.json")


if __name__ == "__main__":
    main()
