"""Download and parse Geofabrik OpenStreetMap extracts for walk access metrics."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import osmium
import requests

from tool import access, net
from tool import states as state_meta

SLUGS = dict(state_meta.OSM_SLUGS)
BASE_URL = "https://download.geofabrik.de/north-america/us"
CHUNK_SIZE = 256 * 1024
CONNECT_TIMEOUT = 20
READ_TIMEOUT = 30
STALL_WINDOW = 60.0
MIN_PROGRESS_BYTES = 512 * 1024
DOWNLOAD_ATTEMPTS = 4
PROGRESS_INTERVAL = 5.0


class _DownloadStall(RuntimeError):
    """Raised when an extract download makes too little progress."""


def extract_path(state: str, directory: Path) -> Path:
    return Path(directory) / f"{SLUGS[state]}-latest.osm.pbf"


def _header(response, name: str) -> str | None:
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    getter = getattr(headers, "get", None)
    if not callable(getter):
        return None
    value = getter(name)
    return str(value) if value is not None else None


def _content_range(response) -> tuple[int | None, int | None]:
    value = _header(response, "Content-Range")
    if not value:
        return None, None
    unit, _, rest = value.strip().partition(" ")
    if unit.lower() != "bytes":
        return None, None
    span, _, total = rest.partition("/")
    start, _, _end = span.partition("-")
    try:
        start_value = int(start)
    except ValueError:
        return None, None
    if total.strip() == "*":
        return start_value, None
    try:
        total_value = int(total)
    except ValueError:
        total_value = None
    return start_value, total_value


def _content_length(response) -> int | None:
    value = _header(response, "Content-Length")
    if value is None:
        return None
    try:
        length = int(value.strip())
    except ValueError:
        return None
    return length if length >= 0 else None


def _response_chunks(response):
    raw = getattr(response, "raw", None)
    read1 = getattr(raw, "read1", None)
    if callable(read1):
        while True:
            chunk = read1(CHUNK_SIZE, decode_content=True)
            if not chunk:
                break
            yield chunk
        return
    for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
        if chunk:
            yield chunk


def download_extract(
    state: str,
    directory: Path,
    http=requests.get,
    progress=None,
    sleep=time.sleep,
) -> Path:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = extract_path(state, directory)
    part = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.part")
    url = f"{BASE_URL}/{SLUGS[state]}-latest.osm.pbf"
    try:
        last_error = None
        for attempt in range(DOWNLOAD_ATTEMPTS):
            offset = part.stat().st_size if part.exists() else 0
            response = None
            try:
                kwargs = {"stream": True, "timeout": (CONNECT_TIMEOUT, READ_TIMEOUT)}
                if offset > 0:
                    kwargs["headers"] = {"Range": f"bytes={offset}-"}
                response = net.request_with_retry(
                    url,
                    http=http,
                    kwargs=kwargs,
                    attempts=1,
                    label="OSM extract download",
                )
                status = getattr(response, "status_code", 200)
                if status == 206:
                    start, total = _content_range(response)
                    if start != offset:
                        raise _DownloadStall(
                            "OSM extract download returned an invalid byte range"
                        )
                    expected = total
                    mode = "ab"
                else:
                    offset = 0
                    expected = _content_length(response)
                    mode = "wb"
                done = offset
                started = time.monotonic()
                window_start = started
                window_bytes = done
                last_report = started
                report_bytes = done
                if progress is not None:
                    progress(done, expected, 0.0)
                with part.open(mode) as handle:
                    for chunk in _response_chunks(response):
                        handle.write(chunk)
                        done += len(chunk)
                        now = time.monotonic()
                        if progress is not None and now - last_report >= PROGRESS_INTERVAL:
                            elapsed = max(now - last_report, 1e-9)
                            progress(done, expected, (done - report_bytes) / elapsed)
                            last_report = now
                            report_bytes = done
                        if now - window_start >= STALL_WINDOW:
                            if done - window_bytes < MIN_PROGRESS_BYTES:
                                raise _DownloadStall(
                                    f"OSM extract download stalled: {done} bytes in "
                                    f"{int(now - started)}s"
                                )
                            window_start = now
                            window_bytes = done
                if expected is not None and done < expected:
                    raise _DownloadStall(
                        f"OSM extract download incomplete: {done} of {expected} bytes"
                    )
                if progress is not None:
                    now = time.monotonic()
                    elapsed = max(now - last_report, 1e-9)
                    progress(done, expected, (done - report_bytes) / elapsed)
                part.replace(path)
                return path
            except net.HttpRequestError as exc:
                last_error = exc
                if exc.status == 416 and offset > 0:
                    try:
                        part.unlink()
                    except OSError:
                        pass
                    if attempt + 1 < DOWNLOAD_ATTEMPTS:
                        sleep(net.backoff_delay(attempt))
                        continue
                    raise
                if not exc.retryable or attempt + 1 >= DOWNLOAD_ATTEMPTS:
                    raise
                sleep(net.backoff_delay(attempt))
            except Exception as exc:
                last_error = exc
                if attempt + 1 >= DOWNLOAD_ATTEMPTS:
                    if isinstance(exc, _DownloadStall):
                        raise
                    raise RuntimeError(
                        net.scrub_secrets(f"OSM extract download failed: {type(exc).__name__}")
                    ) from None
                sleep(net.backoff_delay(attempt))
            finally:
                if response is not None:
                    close = getattr(response, "close", None)
                    if callable(close):
                        close()
        raise last_error
    except BaseException:
        try:
            part.unlink()
        except OSError:
            pass
        raise


def ensure_extract(state: str, directory: Path, http=requests.get, progress=None) -> Path:
    """Return the cached extract, downloading it when the file is absent or empty."""
    path = extract_path(state, directory)
    if path.exists() and path.stat().st_size > 0:
        return path
    return download_extract(state, directory, http=http, progress=progress)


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
