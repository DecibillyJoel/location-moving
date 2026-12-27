"""Score place metrics on a 0 to 100 scale. Higher is better."""
from __future__ import annotations

DEFAULT_WEIGHTS = {
    "walkability": 0.12,
    "amenities": 0.15,
    "commutability": 0.15,
    "cost_of_living": 0.15,
    "crime": 0.18,
    "rent": 0.25,
    "coast": 0.0,
}
AMENITY_TARGETS = {"coffee": 5, "food_drink": 10, "shops": 8, "fitness": 2, "parks": 2, "entertainment": 2}
COMMUTE_PART_WEIGHTS = {"grocery": 30, "pharmacy": 15, "essentials": 20, "transit": 15, "transit_freq": 20}
WALK_M_PER_MIN = 80.0
CRIME_RATE_CEILING = 250


def clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


def rent_cap_for(wage: float, hours: float = 40, share: float = 0.30) -> float:
    return wage * hours * 52 * share / 12


def walkability_score(nat_walk_ind: float) -> float:
    return clamp((nat_walk_ind - 1) / 19 * 100)


def crime_score(rate_per_100k: float) -> float:
    return clamp(100 * (1 - rate_per_100k / CRIME_RATE_CEILING))


def rent_score(rent: float, rent_cap: float) -> float:
    """Return 100 at zero rent and 0 at or above the rent cap."""
    return clamp(100 * (1 - rent / rent_cap))


def coast_score(distance_km: float) -> float:
    return clamp(100 * (1 - distance_km / 1000))


def cost_of_living_score(index: float) -> float:
    """Return 100 at an index of 80 or less, 50 at 100, and 0 at 120 or more."""
    return clamp(100 * (120 - index) / 40)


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
