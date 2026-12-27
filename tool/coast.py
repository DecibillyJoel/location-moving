"""Approximate distance from a point to the US Atlantic and Gulf coast."""
from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0

# Reference points from Maine to the Texas border, along the Atlantic and Gulf coast.
COAST_POINTS: list[tuple[float, float]] = [
    (43.66, -70.25),  # Portland, ME
    (42.36, -71.06),  # Boston, MA
    (41.82, -71.41),  # Providence, RI
    (41.35, -72.10),  # New London, CT
    (40.70, -74.02),  # New York, NY
    (39.36, -74.42),  # Atlantic City, NJ
    (38.94, -74.92),  # Cape May, NJ
    (38.33, -75.09),  # Ocean City, MD
    (36.85, -75.98),  # Virginia Beach, VA
    (35.96, -75.62),  # Nags Head, NC
    (34.22, -77.94),  # Wilmington, NC
    (33.69, -78.89),  # Myrtle Beach, SC
    (32.78, -79.93),  # Charleston, SC
    (32.08, -80.90),  # Savannah, GA
    (31.15, -81.49),  # Brunswick, GA
    (30.33, -81.65),  # Jacksonville, FL
    (29.21, -81.02),  # Daytona Beach, FL
    (26.71, -80.05),  # West Palm Beach, FL
    (25.76, -80.19),  # Miami, FL
    (24.56, -81.78),  # Key West, FL
    (26.64, -81.87),  # Fort Myers, FL
    (27.95, -82.46),  # Tampa, FL
    (29.14, -83.03),  # Cedar Key, FL
    (29.73, -84.98),  # Apalachicola, FL
    (30.42, -87.22),  # Pensacola, FL
    (30.69, -88.04),  # Mobile, AL
    (30.37, -89.09),  # Gulfport, MS
    (29.95, -90.07),  # New Orleans, LA
    (29.30, -94.80),  # Galveston, TX
    (27.80, -97.40),  # Corpus Christi, TX
    (25.90, -97.50),  # Brownsville, TX
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def coast_distance_km(lat: float, lon: float) -> float:
    return min(haversine_km(lat, lon, lat2, lon2) for lat2, lon2 in COAST_POINTS)
