"""EPA National Walkability Index state-wide block group query (keyless ArcGIS)."""
from __future__ import annotations

import requests

URL = "https://geodata.epa.gov/arcgis/rest/services/OA/WalkabilityIndex/MapServer/0/query"
PAGE_SIZE = 1000


def fetch_state_block_groups(state_fips: str, http=requests.get) -> list[dict]:
    rows = []
    offset = 0
    while True:
        params = {
            "where": f"STATEFP='{state_fips}'",
            "outFields": "GEOID20,NatWalkInd",
            "returnGeometry": "false",
            "f": "json",
            "resultOffset": offset,
            "resultRecordCount": PAGE_SIZE,
        }
        response = http(URL, params=params, timeout=120)
        response.raise_for_status()
        payload = response.json()
        if payload.get("error"):
            raise RuntimeError(f"EPA walkability query failed: {payload['error']}")
        features = payload.get("features") or []
        for feature in features:
            attributes = feature.get("attributes") or {}
            score = attributes.get("NatWalkInd")
            geoid = attributes.get("GEOID20")
            if score is None or not geoid:
                continue
            rows.append({"geoid": geoid, "nat_walk_ind": float(score)})
        if len(features) < PAGE_SIZE:
            break
        offset += len(features)
    return rows
