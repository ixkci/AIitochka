"""Build geographic Innopolis cases for three levels and four demand periods."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "innopolis-scenario.json"
OUTPUT = ROOT / "innopolis" / "cases"

EASY = {"university", "sport", "popov", "quarter"}
MEDIUM = EASY | {"clinic", "artspace", "rosatom"}

# Lecture 14, slides 21–22. Relative weights model the expected destinations
# and overnight staging. The existing map provides the station sizes.
WINDOWS = {"morning": 180, "daytime": 420, "evening": 300, "night": 540}
ZONE = {
    "university": "university", "sport": "leisure", "clinic": "services",
    "popov": "business", "south": "leisure", "quarter": "residential",
    "artspace": "leisure", "rosatom": "business", "innopark": "business",
    "residential-center": "residential",
}
DEMAND = {
    "morning": {"residential": 2, "university": 7, "business": 4, "leisure": 1, "services": 2},
    "daytime": {"residential": 1, "university": 3, "business": 7, "leisure": 4, "services": 4},
    "evening": {"residential": 6, "university": 1, "business": 2, "leisure": 6, "services": 2},
    "night": {"residential": 8, "university": 1, "business": 1, "leisure": 1, "services": 1},
}


def profile(stations, period, total):
    """Allocate the fleet in proportion to station size and period demand."""
    weights = [
        max(1, station["available"] + station["target"]) * DEMAND[period][ZONE[station["id"]]]
        for station in stations
    ]
    total_weight = sum(weights)
    shares = [divmod(weight * total, total_weight) for weight in weights]
    stocks = [amount for amount, _ in shares]
    remaining = total - sum(stocks)
    ranking = sorted(range(len(stations)), key=lambda index: (-shares[index][1], stations[index]["id"]))
    for index in ranking[:remaining]:
        stocks[index] += 1
    return stocks


def main():
    document = json.loads(BASE.read_text(encoding="utf-8-sig"))
    original = document["scenario"]
    fleet = sum(station["available"] for station in original["stations"])
    periods = tuple(WINDOWS)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for level, ids, total in (("easy", EASY, 150), ("medium", MEDIUM, 175), ("hard", None, fleet)):
        stations = [station for station in original["stations"] if ids is None or station["id"] in ids]
        if ids is not None and {station["id"] for station in stations} != ids:
            raise ValueError(f"{level} station set does not match the geographic map")
        stocks = {period: profile(stations, period, total) for period in periods}
        for index, period in enumerate(periods):
            available, target = stocks[periods[index - 1]], stocks[period]
            stops = [
                {**station, "available": start, "target": goal}
                for station, start, goal in zip(stations, available, target, strict=True)
            ]
            name = f"innopolis_{level}" if period == "evening" else f"innopolis_{level}_{period}"
            scenario = {
                **original, "id": name, "difficulty": level, "period": period,
                "deadline_minutes": WINDOWS[period], "stations": stops,
            }
            title = f"Innopolis - {level.title()} · {period.title()} ({len(stops)} stations)"
            case = {**document, "title": title, "scenario": scenario}
            (OUTPUT / f"{name}.json").write_text(
                json.dumps(case, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
            )


if __name__ == "__main__":
    main()
