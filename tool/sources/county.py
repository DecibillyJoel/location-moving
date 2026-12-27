"""County and block group lookup from the Census Geocoder (keyless)."""
from __future__ import annotations

import requests

URL = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"


def lookup_point(lat: float, lon: float, http=requests.get) -> dict | None:
    params = {
        "x": lon,
        "y": lat,
        "benchmark": "Public_AR_Current",
        "vintage": "Census2010_Current",
        "format": "json",
    }
    response = http(URL, params=params, timeout=60)
    response.raise_for_status()
    result = (response.json() or {}).get("result") or {}
    geographies = result.get("geographies") or {}
    counties = geographies.get("Counties") or []
    blocks = geographies.get("Census Blocks") or geographies.get("2020 Census Blocks") or []
    county_name = counties[0].get("NAME") if counties else None
    block_geoid = blocks[0].get("GEOID") if blocks else None
    block_group = block_geoid[:12] if block_geoid else None
    if county_name is None and block_group is None:
        return None
    return {"county_name": county_name, "block_group": block_group}
