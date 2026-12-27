"""EPA National Walkability Index state-wide block group query (keyless ArcGIS)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import requests

URL = "https://geodata.epa.gov/arcgis/rest/services/OA/WalkabilityIndex/MapServer/0/query"
PAGE_SIZE = 1000
WORKERS = 8


def _fetch_page(state_fips: str, offset: int, http) -> list[dict]:
    params = {
        "where": f"STATEFP='{state_fips}'",
        "outFields": "GEOID20,NatWalkInd",
        "returnGeometry": "false",
        "f": "json",
        "resultOffset": offset,
        "resultRecordCount": PAGE_SIZE,
    }
    response = http(URL, params=params, timeout=180)
    response.raise_for_status()
    payload = response.json()
    if payload.get("error"):
        raise RuntimeError(f"EPA walkability query failed: {payload['error']}")
    return payload.get("features") or []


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
                rows.append({"geoid": geoid, "nat_walk_ind": float(score)})
            if len(features) < PAGE_SIZE:
                done = True
        if done:
            break
        offset += workers * PAGE_SIZE
    return rows
