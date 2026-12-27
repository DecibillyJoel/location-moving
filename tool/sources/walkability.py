"""EPA National Walkability Index point query (keyless ArcGIS FeatureServer)."""
from __future__ import annotations

import json

import requests

URL = "https://geodata.epa.gov/arcgis/rest/services/OA/WalkabilityIndex/MapServer/0/query"


def query_point(lat: float, lon: float, http=requests.get) -> dict | None:
    params = {
        "geometry": json.dumps({"x": lon, "y": lat}),
        "geometryType": "esriGeometryPoint",
        "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "GEOID20,NatWalkInd",
        "returnGeometry": "false",
        "f": "json",
    }
    response = http(URL, params=params, timeout=60)
    response.raise_for_status()
    payload = response.json()
    features = payload.get("features") or []
    if not features:
        return None
    attributes = features[0].get("attributes") or {}
    score = attributes.get("NatWalkInd")
    if score is None:
        return None
    return {"nat_walk_ind": float(score), "block_group": attributes.get("GEOID20")}
