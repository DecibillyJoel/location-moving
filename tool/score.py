"""Score place metrics on a 0 to 100 scale. Higher is better."""
from __future__ import annotations

import math

DEFAULT_WEIGHTS = {
    "well_roundedness": 0.20,
    "rent": 0.20,
    "crime": 0.20,
    "property_crime": 0.10,
    "cost_of_living": 0.20,
    "commutability": 0.05,
    "internet": 0.0125,
    "amenities": 0.0125,
    "demographics": 0.0125,
    "walkability": 0.0125,
    "coast": 0.0,
}
AMENITY_TARGETS = {
    "coffee": 5,
    "food_drink": 10,
    "shops": 8,
    "fitness": 2,
    "parks": 2,
    "entertainment": 2,
    "nightlife": 3,
    "social": 2,
    "music": 1,
    "gaming": 1,
    "tech": 1,
    "nerd": 1,
}
COMMUTE_PART_WEIGHTS = {"grocery": 30, "pharmacy": 15, "essentials": 20, "transit": 15, "transit_freq": 20}
INTERNET_PART_WEIGHTS = {"wired": 30, "fast": 30, "latency": 25, "tests": 15}
LATENCY_BEST_MS = 20.0
LATENCY_WORST_MS = 80.0
TESTS_TARGET = 1000
WALK_M_PER_MIN = 80.0
CRIME_RATE_PLATEAU = 150.0
CRIME_RATE_CEILING = 325.0
PROPERTY_CRIME_RATE_PLATEAU = 750.0
PROPERTY_CRIME_RATE_CEILING = 1650.0
RENT_ZERO_SHARE = 0.50
AGE_ZERO_LOW = 25.0
AGE_BEST_LOW = 33.0
AGE_BEST_HIGH = 40.0
AGE_ZERO_HIGH = 50.0
DENSITY_ZERO_LOW = 3000.0
DENSITY_BEST_LOW = 6000.0
DENSITY_BEST_HIGH = 15000.0
DENSITY_ZERO_HIGH = 22000.0
DEMOGRAPHICS_PART_WEIGHTS = {"age": 50, "density": 50}


def clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


def rent_cap_for(wage: float, hours: float = 40, share: float = 0.30) -> float:
    return wage * hours * 52 * share / 12


def walkability_score(nat_walk_ind: float) -> float:
    return clamp((nat_walk_ind - 1) / 19 * 100)


def age_score(median_age: float | None) -> float | None:
    """Return 100 from 33 to 40, 0 at 25 or less and 50 or more."""
    if median_age is None:
        return None
    if median_age <= AGE_ZERO_LOW or median_age >= AGE_ZERO_HIGH:
        return 0.0
    if median_age < AGE_BEST_LOW:
        return clamp(100 * (median_age - AGE_ZERO_LOW) / (AGE_BEST_LOW - AGE_ZERO_LOW))
    if median_age <= AGE_BEST_HIGH:
        return 100.0
    return clamp(100 * (AGE_ZERO_HIGH - median_age) / (AGE_ZERO_HIGH - AGE_BEST_HIGH))


def population_density(population: float | None, land_area_sqmi: float | None) -> float | None:
    """Return people per square mile of land. None when population or area is missing or zero."""
    if population is None or land_area_sqmi is None or land_area_sqmi <= 0:
        return None
    return population / land_area_sqmi


def density_score(density: float | None) -> float | None:
    """Return 100 from 6000 to 15000 per sq mi, 0 at 3000 or less and 22000 or more."""
    if density is None:
        return None
    if density <= DENSITY_ZERO_LOW or density >= DENSITY_ZERO_HIGH:
        return 0.0
    if density < DENSITY_BEST_LOW:
        return clamp(100 * (density - DENSITY_ZERO_LOW) / (DENSITY_BEST_LOW - DENSITY_ZERO_LOW))
    if density <= DENSITY_BEST_HIGH:
        return 100.0
    return clamp(100 * (DENSITY_ZERO_HIGH - density) / (DENSITY_ZERO_HIGH - DENSITY_BEST_HIGH))


def demographics_score(median_age: float | None, density: float | None) -> float | None:
    """Equal-weight mean of the present age and density parts. None when both are None."""
    parts: dict[str, float] = {}
    age = age_score(median_age)
    if age is not None:
        parts["age"] = age
    density_part = density_score(density)
    if density_part is not None:
        parts["density"] = density_part
    if not parts:
        return None
    total_weight = sum(DEMOGRAPHICS_PART_WEIGHTS[key] for key in parts)
    return sum(parts[key] * DEMOGRAPHICS_PART_WEIGHTS[key] for key in parts) / total_weight


def crime_score(rate_per_100k: float) -> float:
    if rate_per_100k <= CRIME_RATE_PLATEAU:
        return 100.0
    span = CRIME_RATE_CEILING - CRIME_RATE_PLATEAU
    return clamp(100 * (CRIME_RATE_CEILING - rate_per_100k) / span)


def property_crime_score(rate_per_100k: float) -> float:
    if rate_per_100k <= PROPERTY_CRIME_RATE_PLATEAU:
        return 100.0
    span = PROPERTY_CRIME_RATE_CEILING - PROPERTY_CRIME_RATE_PLATEAU
    return clamp(100 * (PROPERTY_CRIME_RATE_CEILING - rate_per_100k) / span)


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
    """Return 100 at an index of 80 or less and 0 at 200 or more."""
    return clamp(100 * (200 - index) / 120)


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
    """Equal-weight mean of the twelve category sub-scores. Higher is better."""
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
    """Return the lowest score among the weighted metrics. A missing value counts as 0."""
    weights = weights or DEFAULT_WEIGHTS
    keys = [
        key for key, weight in weights.items() if key != "well_roundedness" and weight > 0
    ]
    if not keys:
        return None
    values = [scores.get(key) if scores.get(key) is not None else 0.0 for key in keys]
    return min(values)


def total_score(scores: dict[str, float], weights: dict[str, float] | None = None) -> float:
    weights = weights or DEFAULT_WEIGHTS
    return sum(scores[k] * weights[k] for k in weights)


def available_total(scores: dict[str, float | None], weights: dict[str, float] | None = None) -> float:
    """Weighted sum over the metrics. A missing value counts as 0."""
    weights = weights or DEFAULT_WEIGHTS
    return sum(
        (scores.get(key) if scores.get(key) is not None else 0.0) * weights[key]
        for key in weights
    )
