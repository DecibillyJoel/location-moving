"""County and block group lookup from the Census Geocoder (keyless)."""
from __future__ import annotations

import requests

from tool import net

URL = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"


def lookup_point(lat: float, lon: float, http=None, attempts: int = 4, sleep=None) -> dict | None:
    if http is None:
        http = requests.get
    params = {
        "x": lon,
        "y": lat,
        "benchmark": "Public_AR_Current",
        "vintage": "Census2010_Current",
        "format": "json",
    }
    response = net.request_with_retry(
        URL,
        http=http,
        kwargs={"params": params, "timeout": 60},
        attempts=attempts,
        label="Census Geocoder request",
        sleep=sleep,
    )
    try:
        payload = response.json() or {}
    except ValueError:
        raise RuntimeError("Census Geocoder returned invalid JSON") from None
    if not isinstance(payload, dict):
        raise RuntimeError("Census Geocoder returned an unexpected response")
    result = payload.get("result") or {}
    if not isinstance(result, dict):
        return None
    geographies = result.get("geographies") or {}
    counties = geographies.get("Counties") or []
    blocks = geographies.get("Census Blocks") or geographies.get("2020 Census Blocks") or []
    county_name = counties[0].get("NAME") if counties else None
    block_geoid = blocks[0].get("GEOID") if blocks else None
    block_group = block_geoid[:12] if block_geoid else None
    if county_name is None and block_group is None:
        return None
    return {"county_name": county_name, "block_group": block_group}
