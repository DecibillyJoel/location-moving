"""Download and parse Geofabrik OpenStreetMap extracts for walk access metrics."""
from __future__ import annotations

import os
import threading
from pathlib import Path

import osmium
import requests

from tool import access, net
from tool import states as state_meta

SLUGS = dict(state_meta.OSM_SLUGS)
BASE_URL = "https://download.geofabrik.de/north-america/us"
CHUNK_SIZE = 1 << 20


def extract_path(state: str, directory: Path) -> Path:
    return Path(directory) / f"{SLUGS[state]}-latest.osm.pbf"


def download_extract(state: str, directory: Path, http=requests.get) -> Path:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = extract_path(state, directory)
    part = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.part")
    url = f"{BASE_URL}/{SLUGS[state]}-latest.osm.pbf"
    response = None
    try:
        response = net.request_with_retry(
            url,
            http=http,
            kwargs={"stream": True, "timeout": 600},
            attempts=2,
            label="OSM extract download",
        )
        with part.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                if chunk:
                    handle.write(chunk)
        part.replace(path)
    except BaseException:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()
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
            if not coords:
                return
            lat = sum(lat for lat, _ in coords) / len(coords)
            lon = sum(lon for _, lon in coords) / len(coords)
            self.pois.append({"tokens": tokens, "lat": lat, "lon": lon, "way_nodes": nodes})


def _check_pbf_header(path: Path) -> None:
    if path.suffix.lower() != ".pbf":
        return
    with path.open("rb") as handle:
        size_bytes = handle.read(4)
        if len(size_bytes) != 4:
            raise ValueError("PBF header missing")
        size = int.from_bytes(size_bytes, "big")
        if size <= 0 or size > 64 * 1024:
            raise ValueError("PBF header size is invalid")
        header = handle.read(size)
        if len(header) != size or b"OSMHeader" not in header:
            raise ValueError("PBF header is invalid")


def load_extract(path: Path) -> tuple[list[dict], list[dict]]:
    handler = _Collect()
    path = Path(path)
    try:
        _check_pbf_header(path)
        handler.apply_file(str(path), locations=True)
    except Exception as exc:
        raise RuntimeError(
            f"OSM extract unreadable: {path.name}. Delete the file and run access again."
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
