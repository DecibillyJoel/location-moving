"""EPA National Walkability Index state-wide block group query (keyless ArcGIS)."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import requests

URL = "https://geodata.epa.gov/arcgis/rest/services/OA/WalkabilityIndex/MapServer/0/query"
PAGE_SIZE = 1000
WORKERS = 16


def _value(raw) -> float | None:
    """EPA marks missing transit values with a negative sentinel."""
    if raw is None:
        return None
    value = float(raw)
    return None if value < 0 else value


def _fetch_page(state_fips: str, offset: int, http, attempts: int = 3) -> list[dict]:
    params = {
        "where": f"STATEFP='{state_fips}'",
        "outFields": "GEOID20,NatWalkInd,D4A,D4C",
        "returnGeometry": "false",
        "f": "json",
        "resultOffset": offset,
        "resultRecordCount": PAGE_SIZE,
    }
    for attempt in range(attempts):
        try:
            response = http(URL, params=params, timeout=180)
            status = getattr(response, "status_code", 200)
            if status >= 500:
                raise RuntimeError(f"EPA walkability request failed: HTTP {status}")
            response.raise_for_status()
            payload = response.json()
            if payload.get("error"):
                raise RuntimeError(f"EPA walkability query failed: {payload['error']}")
            return payload.get("features") or []
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(2)
    return []


def fetch_state_block_groups(
    state_fips: str, http=requests.get, workers: int = WORKERS
) -> list[dict]:
    rows = []
    offset = 0
    while True:
        offsets = [offset + i * PAGE_SIZE for i in range(workers)]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pages = list(pool.map(lambda off: _fetch_page(state_fips, off, http), offsets))
        done = False
        for features in pages:
            for feature in features:
                attributes = feature.get("attributes") or {}
                score = attributes.get("NatWalkInd")
                geoid = attributes.get("GEOID20")
                if score is None or not geoid:
                    continue
                rows.append(
                    {
                        "geoid": geoid,
                        "nat_walk_ind": float(score),
                        "transit_dist_m": _value(attributes.get("D4A")),
                        "transit_freq": _value(attributes.get("D4C")),
                    }
                )
            if len(features) < PAGE_SIZE:
                done = True
        if done:
            break
        offset += workers * PAGE_SIZE
    return rows
