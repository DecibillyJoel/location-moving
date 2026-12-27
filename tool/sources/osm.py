"""Download and parse Geofabrik OpenStreetMap extracts for walk access metrics."""
from __future__ import annotations

from pathlib import Path

import osmium
import requests

from tool import access

SLUGS = {
    "CT": "connecticut",
    "DE": "delaware",
    "GA": "georgia",
    "MD": "maryland",
    "NJ": "new-jersey",
    "NC": "north-carolina",
    "PA": "pennsylvania",
    "RI": "rhode-island",
    "SC": "south-carolina",
    "TN": "tennessee",
    "VA": "virginia",
}
BASE_URL = "https://download.geofabrik.de/north-america/us"
CHUNK_SIZE = 1 << 20


def extract_path(state: str, directory: Path) -> Path:
    return Path(directory) / f"{SLUGS[state]}-latest.osm.pbf"


def download_extract(state: str, directory: Path, http=requests.get) -> Path:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = extract_path(state, directory)
    part = path.with_name(path.name + ".part")
    url = f"{BASE_URL}/{SLUGS[state]}-latest.osm.pbf"
    with http(url, stream=True, timeout=600) as response:
        response.raise_for_status()
        with part.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                if chunk:
                    handle.write(chunk)
    part.replace(path)
    return path


def ensure_extract(state: str, directory: Path, http=requests.get) -> Path:
    """Return the cached extract, downloading it when the file is absent or empty."""
    path = extract_path(state, directory)
    if path.exists() and path.stat().st_size > 0:
        return path
    return download_extract(state, directory, http=http)


class _Collect(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.ways: list[dict] = []
        self.pois: list[dict] = []

    def node(self, node):
        if not node.location.valid():
            return
        tokens = access.classify(dict(node.tags))
        if tokens:
            self.pois.append(
                {
                    "tokens": tokens,
                    "lat": node.location.lat,
                    "lon": node.location.lon,
                    "way_nodes": None,
                }
            )

    def way(self, way):
        tags = dict(way.tags)
        nodes = [node.ref for node in way.nodes]
        coords = []
        for node in way.nodes:
            if not node.location.valid():
                return
            coords.append((node.location.lat, node.location.lon))
        if access.is_walkable(tags):
            self.ways.append({"nodes": nodes, "coords": coords})
        tokens = access.classify(tags)
        if tokens and way.is_closed():
            self.pois.append({"tokens": tokens, "lat": None, "lon": None, "way_nodes": nodes})


def load_extract(path: Path) -> tuple[list[dict], list[dict]]:
    handler = _Collect()
    try:
        handler.apply_file(str(path), locations=True)
    except Exception as exc:
        raise RuntimeError(
            f"OSM extract unreadable: {Path(path).name}. Delete the file and run access again."
        ) from exc
    return handler.ways, handler.pois


def compute_state_rows(path: Path, places: list[dict]) -> list[dict]:
    ways, pois = load_extract(path)
    walkshed = access.Walkshed(access.build_graph(ways), pois)
    rows = []
    for place in places:
        lat, lon = place.get("lat"), place.get("lon")
        if lat is None or lon is None:
            continue
        got = walkshed.measure(lat, lon)
        if got is None:
            continue
        rows.append({"geoid": place["geoid"], **got})
    return rows
