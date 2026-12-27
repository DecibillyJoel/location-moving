"""Score place metrics on a 0 to 100 scale. Higher is better."""
from __future__ import annotations

DEFAULT_WEIGHTS = {"walkability": 0.35, "crime": 0.25, "rent": 0.40, "coast": 0.0}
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
    return clamp(100 * (1 - rent / (2 * rent_cap)))


def coast_score(distance_km: float) -> float:
    return clamp(100 * (1 - distance_km / 1000))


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
