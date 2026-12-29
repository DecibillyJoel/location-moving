"""Score place metrics on a 0 to 100 scale. Higher is better."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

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


@dataclass(frozen=True)
class ScoreParams:
    """Tunable thresholds and targets for the scoring ramps."""

    crime_rate_plateau: float = CRIME_RATE_PLATEAU
    crime_rate_ceiling: float = CRIME_RATE_CEILING
    property_crime_rate_plateau: float = PROPERTY_CRIME_RATE_PLATEAU
    property_crime_rate_ceiling: float = PROPERTY_CRIME_RATE_CEILING
    rent_zero_share: float = RENT_ZERO_SHARE
    age_zero_low: float = AGE_ZERO_LOW
    age_best_low: float = AGE_BEST_LOW
    age_best_high: float = AGE_BEST_HIGH
    age_zero_high: float = AGE_ZERO_HIGH
    density_zero_low: float = DENSITY_ZERO_LOW
    density_best_low: float = DENSITY_BEST_LOW
    density_best_high: float = DENSITY_BEST_HIGH
    density_zero_high: float = DENSITY_ZERO_HIGH
    amenity_targets: dict[str, float] = field(
        default_factory=lambda: dict(AMENITY_TARGETS)
    )


def _finite(value) -> float | None:
    """Return a finite float, or None for booleans, non-numbers, NaN, and infinity."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    number = _finite(value)
    if number is None:
        return lo
    return max(lo, min(hi, number))


def rent_cap_for(wage: float, hours: float = 40, share: float = 0.30) -> float:
    return wage * hours * 52 * share / 12


def walkability_score(nat_walk_ind: float) -> float:
    value = _finite(nat_walk_ind)
    if value is None:
        return 0.0
    return clamp((value - 1) / 19 * 100)


def age_score(median_age: float | None, params: ScoreParams | None = None) -> float | None:
    """Return 100 from 33 to 40, 0 at 25 or less and 50 or more."""
    value = _finite(median_age)
    if value is None:
        return None
    p = params or ScoreParams()
    if value <= p.age_zero_low or value >= p.age_zero_high:
        return 0.0
    if value < p.age_best_low:
        return clamp(100 * (value - p.age_zero_low) / (p.age_best_low - p.age_zero_low))
    if value <= p.age_best_high:
        return 100.0
    return clamp(100 * (p.age_zero_high - value) / (p.age_zero_high - p.age_best_high))


def population_density(population: float | None, land_area_sqmi: float | None) -> float | None:
    """Return people per square mile of land. None when population or area is missing or zero."""
    pop = _finite(population)
    area = _finite(land_area_sqmi)
    if pop is None or area is None or pop < 0 or area <= 0:
        return None
    return pop / area


def density_score(density: float | None, params: ScoreParams | None = None) -> float | None:
    """Return 100 from 6000 to 15000 per sq mi, 0 at 3000 or less and 22000 or more."""
    value = _finite(density)
    if value is None:
        return None
    p = params or ScoreParams()
    if value <= p.density_zero_low or value >= p.density_zero_high:
        return 0.0
    if value < p.density_best_low:
        return clamp(100 * (value - p.density_zero_low) / (p.density_best_low - p.density_zero_low))
    if value <= p.density_best_high:
        return 100.0
    return clamp(100 * (p.density_zero_high - value) / (p.density_zero_high - p.density_best_high))


def demographics_score(
    median_age: float | None, density: float | None, params: ScoreParams | None = None
) -> float | None:
    """Equal-weight mean of the present age and density parts. None when both are None."""
    parts: dict[str, float] = {}
    age = age_score(median_age, params)
    if age is not None:
        parts["age"] = age
    density_part = density_score(density, params)
    if density_part is not None:
        parts["density"] = density_part
    if not parts:
        return None
    total_weight = sum(DEMOGRAPHICS_PART_WEIGHTS[key] for key in parts)
    return sum(parts[key] * DEMOGRAPHICS_PART_WEIGHTS[key] for key in parts) / total_weight


def crime_score(rate_per_100k: float, params: ScoreParams | None = None) -> float:
    value = _finite(rate_per_100k)
    if value is None:
        return 0.0
    p = params or ScoreParams()
    if value <= p.crime_rate_plateau:
        return 100.0
    span = p.crime_rate_ceiling - p.crime_rate_plateau
    return clamp(100 * (p.crime_rate_ceiling - value) / span)


def property_crime_score(rate_per_100k: float, params: ScoreParams | None = None) -> float:
    value = _finite(rate_per_100k)
    if value is None:
        return 0.0
    p = params or ScoreParams()
    if value <= p.property_crime_rate_plateau:
        return 100.0
    span = p.property_crime_rate_ceiling - p.property_crime_rate_plateau
    return clamp(100 * (p.property_crime_rate_ceiling - value) / span)


def rent_score(
    rent: float, rent_cap: float, zero_rent: float | None = None, params: ScoreParams | None = None
) -> float:
    """Return 100 at or below the rent cap and 0 at or above 50% of monthly wage."""
    p = params or ScoreParams()
    rent_value = _finite(rent)
    cap_value = _finite(rent_cap)
    if rent_value is None or cap_value is None:
        return 0.0
    if zero_rent is None:
        zero_rent = cap_value * p.rent_zero_share / 0.30
    zero_value = _finite(zero_rent)
    if zero_value is None:
        return 0.0
    if zero_value <= cap_value:
        return 100.0 if rent_value <= cap_value else 0.0
    return clamp(100 * (zero_value - rent_value) / (zero_value - cap_value))


def cost_of_living_score(index: float) -> float:
    """Return 100 at an index of 80 or less and 0 at 200 or more."""
    value = _finite(index)
    if value is None:
        return 0.0
    return clamp(100 * (200 - value) / 120)


def internet_score(
    wired_share: float | None,
    fast_share: float | None,
    latency_ms: float | None,
    tests: int | None,
) -> float | None:
    """Weighted mean of the present internet parts. None when every argument is None."""
    parts: dict[str, float] = {}
    wired = _finite(wired_share)
    fast = _finite(fast_share)
    latency = _finite(latency_ms)
    count = _finite(tests)
    if wired is not None:
        parts["wired"] = clamp(100 * wired)
    if fast is not None:
        parts["fast"] = clamp(100 * fast)
    if latency is not None:
        parts["latency"] = clamp(
            100 * (LATENCY_WORST_MS - latency) / (LATENCY_WORST_MS - LATENCY_BEST_MS)
        )
    if count is not None:
        count = max(0.0, count)
        parts["tests"] = clamp(100 * math.log10(1 + count) / math.log10(1 + TESTS_TARGET))
    if not parts:
        return None
    total_weight = sum(INTERNET_PART_WEIGHTS[key] for key in parts)
    return sum(parts[key] * INTERNET_PART_WEIGHTS[key] for key in parts) / total_weight


def amenity_score(counts: dict[str, int], params: ScoreParams | None = None) -> float:
    """Equal-weight mean of the twelve category sub-scores. Higher is better."""
    p = params or ScoreParams()
    targets = p.amenity_targets
    if not targets:
        return 0.0
    total = 0.0
    for category, target in targets.items():
        if not isinstance(counts, dict):
            count = 0.0
        else:
            count = _finite(counts.get(category)) or 0.0
        total += min(1.0, max(0.0, count) / target) * 100
    return total / len(targets)


def _walk_minutes_score(meters: float | None, best_min: float, worst_min: float) -> float:
    """Return 100 at or below best_min and 0 at or above worst_min. None gives 0."""
    value = _finite(meters)
    if value is None:
        return 0.0
    minutes = max(0.0, value) / WALK_M_PER_MIN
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
    essentials_value = _finite(essentials)
    if essentials_value is not None:
        parts["essentials"] = min(1.0, max(0.0, essentials_value) / 5) * 100
    freq_value = _finite(transit_freq)
    if freq_value is not None:
        parts["transit_freq"] = min(1.0, max(0.0, freq_value) / 20) * 100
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
    values = [( _finite(scores.get(key)) or 0.0) for key in keys]
    return min(values)


def total_score(scores: dict[str, float], weights: dict[str, float] | None = None) -> float:
    weights = weights or DEFAULT_WEIGHTS
    return sum(
        (_finite(scores.get(key)) or 0.0) * weight
        for key, weight in weights.items()
        if weight > 0
    )


def available_total(scores: dict[str, float | None], weights: dict[str, float] | None = None) -> float:
    """Weighted sum over the active metrics. A missing value counts as 0."""
    weights = weights or DEFAULT_WEIGHTS
    return sum(
        (_finite(scores.get(key)) or 0.0) * weight
        for key, weight in weights.items()
        if weight > 0
    )
