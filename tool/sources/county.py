"""County lookup from the Census TIGERweb service (keyless ArcGIS)."""
from __future__ import annotations

import json

import requests

URL = (
    "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/"
    "State_County/MapServer/1/query"
)


def lookup_county(lat: float, lon: float, http=requests.get) -> str | None:
    params = {
        "geometry": json.dumps({"x": lon, "y": lat}),
        "geometryType": "esriGeometryPoint",
        "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "NAME,GEOID",
        "returnGeometry": "false",
        "f": "json",
    }
    response = http(URL, params=params, timeout=60)
    response.raise_for_status()
    features = response.json().get("features") or []
    if not features:
        return None
    return (features[0].get("attributes") or {}).get("NAME")
