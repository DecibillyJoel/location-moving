"""Score place metrics on a 0 to 100 scale. Higher is better."""
from __future__ import annotations

import math

DEFAULT_WEIGHTS = {
    "well_roundedness": 0.5,
    "rent": 0.053498,
    "crime": 0.088477,
    "property_crime": 0.088477,
    "internet": 0.061728,
    "amenities": 0.026749,
    "commutability": 0.080247,
    "cost_of_living": 0.080247,
    "walkability": 0.020576,
    "coast": 0.0,
}
AMENITY_TARGETS = {"coffee": 5, "food_drink": 10, "shops": 8, "fitness": 2, "parks": 2, "entertainment": 2}
COMMUTE_PART_WEIGHTS = {"grocery": 30, "pharmacy": 15, "essentials": 20, "transit": 15, "transit_freq": 20}
INTERNET_PART_WEIGHTS = {"wired": 30, "fast": 30, "latency": 25, "tests": 15}
LATENCY_BEST_MS = 20.0
LATENCY_WORST_MS = 80.0
TESTS_TARGET = 1000
WALK_M_PER_MIN = 80.0
CRIME_RATE_CEILING = 250
PROPERTY_CRIME_RATE_CEILING = 1600
RENT_ZERO_SHARE = 0.50


def clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


def rent_cap_for(wage: float, hours: float = 40, share: float = 0.30) -> float:
    return wage * hours * 52 * share / 12


def walkability_score(nat_walk_ind: float) -> float:
    return clamp((nat_walk_ind - 1) / 19 * 100)


def crime_score(rate_per_100k: float) -> float:
    return clamp(100 * (1 - rate_per_100k / CRIME_RATE_CEILING))


def property_crime_score(rate_per_100k: float) -> float:
    return clamp(100 * (1 - rate_per_100k / PROPERTY_CRIME_RATE_CEILING))


def rent_score(rent: float, rent_cap: float, zero_rent: float | None = None) -> float:
    """Return 100 at or below the rent cap and 0 at or above 50% of monthly wage."""
    if zero_rent is None:
        zero_rent = rent_cap * RENT_ZERO_SHARE / 0.30
    if zero_rent <= rent_cap:
        return 100.0 if rent <= rent_cap else 0.0
    return clamp(100 * (zero_rent - rent) / (zero_rent - rent_cap))


def coast_score(distance_km: float) -> float:
    return clamp(100 * (1 - distance_km / 1000))


def cost_of_living_score(index: float) -> float:
    """Return 100 at an index of 80 or less, 50 at 100, and 0 at 120 or more."""
    return clamp(100 * (120 - index) / 40)


def internet_score(
    wired_share: float | None,
    fast_share: float | None,
    latency_ms: float | None,
    tests: int | None,
) -> float | None:
    """Weighted mean of the present internet parts. None when every argument is None."""
    parts: dict[str, float] = {}
    if wired_share is not None:
        parts["wired"] = clamp(100 * wired_share)
    if fast_share is not None:
        parts["fast"] = clamp(100 * fast_share)
    if latency_ms is not None:
        parts["latency"] = clamp(
            100 * (LATENCY_WORST_MS - latency_ms) / (LATENCY_WORST_MS - LATENCY_BEST_MS)
        )
    if tests is not None:
        parts["tests"] = clamp(100 * math.log10(1 + tests) / math.log10(1 + TESTS_TARGET))
    if not parts:
        return None
    total_weight = sum(INTERNET_PART_WEIGHTS[key] for key in parts)
    return sum(parts[key] * INTERNET_PART_WEIGHTS[key] for key in parts) / total_weight


def amenity_score(counts: dict[str, int]) -> float:
    """Equal-weight mean of the six category sub-scores. Higher is better."""
    total = 0.0
    for category, target in AMENITY_TARGETS.items():
        total += min(1.0, (counts.get(category) or 0) / target) * 100
    return total / len(AMENITY_TARGETS)


def _walk_minutes_score(meters: float | None, best_min: float, worst_min: float) -> float:
    """Return 100 at or below best_min and 0 at or above worst_min. None gives 0."""
    if meters is None:
        return 0.0
    minutes = meters / WALK_M_PER_MIN
    return clamp(100 * (worst_min - minutes) / (worst_min - best_min))


def commutability_score(
    grocery_walk_m: float | None,
    pharmacy_walk_m: float | None,
    transit_walk_m: float | None,
    essentials: int | None,
    transit_freq: float | None,
) -> float | None:
    """Weighted mean of the parts that have data. None when every argument is None."""
    values = (grocery_walk_m, pharmacy_walk_m, transit_walk_m, essentials, transit_freq)
    if all(value is None for value in values):
        return None
    parts = {
        "grocery": _walk_minutes_score(grocery_walk_m, 5, 20),
        "pharmacy": _walk_minutes_score(pharmacy_walk_m, 5, 20),
        "transit": _walk_minutes_score(transit_walk_m, 3, 15),
    }
    if essentials is not None:
        parts["essentials"] = min(1.0, essentials / 5) * 100
    if transit_freq is not None:
        parts["transit_freq"] = min(1.0, transit_freq / 20) * 100
    total_weight = sum(COMMUTE_PART_WEIGHTS[key] for key in parts)
    return sum(parts[key] * COMMUTE_PART_WEIGHTS[key] for key in parts) / total_weight


def well_roundedness_score(
    scores: dict[str, float | None], weights: dict[str, float] | None = None
) -> float | None:
    """Return the lowest score among the present metrics with a positive weight."""
    weights = weights or DEFAULT_WEIGHTS
    values = [
        value
        for key, value in scores.items()
        if key != "well_roundedness" and value is not None and weights.get(key, 0) > 0
    ]
    return min(values) if values else None


def total_score(scores: dict[str, float], weights: dict[str, float] | None = None) -> float:
    weights = weights or DEFAULT_WEIGHTS
    return sum(scores[k] * weights[k] for k in weights)


def available_total(scores: dict[str, float | None], weights: dict[str, float] | None = None) -> float:
    """Weighted mean over the metrics that have a value. Weights are renormalized."""
    weights = weights or DEFAULT_WEIGHTS
    present = {k: v for k, v in scores.items() if v is not None}
    total_weight = sum(weights[k] for k in present)
    if total_weight == 0:
        return 0.0
    return sum(present[k] * weights[k] for k in present) / total_weight
