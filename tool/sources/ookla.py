"""Ookla Open Data measured fixed-broadband tiles."""
from __future__ import annotations

import datetime as dt
import math
import os
import re
import threading
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import requests

from tool import net
from tool.geo import haversine_km

BASE_URL = (
    "https://ookla-open-data.s3.amazonaws.com/parquet/performance/type=fixed/"
    "year={year}/quarter={quarter}/{date}_performance_fixed_tiles.parquet"
)
COLUMNS = ("quadkey", "avg_d_kbps", "avg_u_kbps", "avg_lat_ms", "tests")
RADIUS_KM = 2.0
ZOOM = 16
EARTH_CIRCUMFERENCE_M = 40075016.686


def tile_to_quadkey(x: int, y: int, zoom: int) -> str:
    digits = []
    for i in range(zoom, 0, -1):
        mask = 1 << (i - 1)
        digit = (1 if x & mask else 0) + (2 if y & mask else 0)
        digits.append(str(digit))
    return "".join(digits)


def quadkey_to_tile(quadkey: str) -> tuple[int, int]:
    x = 0
    y = 0
    for char in quadkey:
        x = x * 2 + (1 if char in "13" else 0)
        y = y * 2 + (1 if char in "23" else 0)
    return x, y


def tile_bounds(quadkey: str) -> tuple[float, float, float, float]:
    x, y = quadkey_to_tile(quadkey)
    n = 2 ** len(quadkey)
    lon_min = x / n * 360 - 180
    lon_max = (x + 1) / n * 360 - 180
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    return lat_min, lat_max, lon_min, lon_max


def tile_center(quadkey: str) -> tuple[float, float]:
    x, y = quadkey_to_tile(quadkey)
    n = 2 ** len(quadkey)
    lon = (x + 0.5) / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 0.5) / n))))
    return lat, lon


def latlon_to_quadkey(lat: float, lon: float, zoom: int = ZOOM) -> str:
    n = 2 ** zoom
    x = int((lon + 180) / 360 * n)
    rad = math.radians(lat)
    y = int((1 - math.log(math.tan(rad) + 1 / math.cos(rad)) / math.pi) / 2 * n)
    x = min(max(x, 0), n - 1)
    y = min(max(y, 0), n - 1)
    return tile_to_quadkey(x, y, zoom)


def tiles_within_radius(lat: float, lon: float, radius_km: float = RADIUS_KM) -> list[str]:
    n = 2 ** ZOOM
    x0, y0 = quadkey_to_tile(latlon_to_quadkey(lat, lon))
    tile_width_m = EARTH_CIRCUMFERENCE_M * math.cos(math.radians(lat)) / n
    tile_height_m = EARTH_CIRCUMFERENCE_M / n
    dx = int(radius_km * 1000 / tile_width_m) + 1
    dy = int(radius_km * 1000 / tile_height_m) + 1
    found = []
    for x in range(x0 - dx, x0 + dx + 1):
        for y in range(y0 - dy, y0 + dy + 1):
            if not (0 <= x < n and 0 <= y < n):
                continue
            quadkey = tile_to_quadkey(x, y, ZOOM)
            center_lat, center_lon = tile_center(quadkey)
            if haversine_km(lat, lon, center_lat, center_lon) <= radius_km:
                found.append(quadkey)
    return found


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def validate_date(date: str) -> str:
    if not isinstance(date, str) or not DATE_RE.fullmatch(date):
        raise ValueError(f"Ookla date must be YYYY-MM-DD: {date!r}")
    try:
        dt.date.fromisoformat(date)
    except ValueError:
        raise ValueError(f"Ookla date is not a valid calendar date: {date!r}") from None
    return date


def file_url(date: str) -> str:
    validate_date(date)
    year, month = date.split("-")[:2]
    quarter = (int(month) - 1) // 3 + 1
    return BASE_URL.format(year=year, quarter=quarter, date=date)


def tile_filename(date: str) -> str:
    validate_date(date)
    return f"{date}_performance_fixed_tiles.parquet"


def ensure_tiles(date: str, directory: Path, http=None) -> Path:
    validate_date(date)
    if http is None:
        http = requests.get
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / tile_filename(date)
    if path.exists() and path.stat().st_size > 0:
        return path
    response = net.request_with_retry(
        file_url(date),
        http=http,
        kwargs={"stream": True, "timeout": 600},
        attempts=2,
        label="Ookla tile download",
    )
    partial = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.part")
    try:
        with partial.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1 << 20):
                if chunk:
                    handle.write(chunk)
        partial.replace(path)
    except BaseException:
        try:
            partial.unlink()
        except OSError:
            pass
        raise
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()
    return path


def _finite(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def read_tiles(path: Path, quadkeys: set[str]) -> dict[str, dict]:
    if not quadkeys:
        return {}
    wanted = pa.array(sorted(quadkeys), type=pa.string())
    tiles: dict[str, dict] = {}
    parquet = pq.ParquetFile(path)
    try:
        for batch in parquet.iter_batches(batch_size=65536, columns=list(COLUMNS)):
            table = pa.Table.from_batches([batch])
            column = pc.cast(table["quadkey"], pa.string())
            mask = pc.is_in(column, value_set=wanted)
            filtered = table.filter(mask)
            if filtered.num_rows == 0:
                continue
            for quadkey, d_kbps, u_kbps, lat_ms, tests in zip(
                filtered["quadkey"].to_pylist(),
                filtered["avg_d_kbps"].to_pylist(),
                filtered["avg_u_kbps"].to_pylist(),
                filtered["avg_lat_ms"].to_pylist(),
                filtered["tests"].to_pylist(),
            ):
                if quadkey in tiles:
                    continue
                tests_value = _finite(tests)
                tiles[quadkey] = {
                    "tests": int(max(0, tests_value)) if tests_value is not None else 0,
                    "lat_ms": _finite(lat_ms),
                    "d_kbps": _finite(d_kbps),
                    "u_kbps": _finite(u_kbps),
                }
    finally:
        close = getattr(parquet, "close", None)
        if callable(close):
            close()
    return tiles


def aggregate_place(tiles: list[dict]) -> dict | None:
    counts = []
    for tile in tiles:
        count = _finite(tile.get("tests"))
        counts.append(int(max(0, count)) if count is not None else 0)
    total_tests = sum(counts)
    if total_tests <= 0:
        return None

    def weighted(key: str) -> float | None:
        weighted_sum = 0.0
        weight = 0
        for tile, count in zip(tiles, counts):
            value = _finite(tile.get(key))
            if count <= 0 or value is None:
                continue
            weighted_sum += value * count
            weight += count
        if weight <= 0:
            return None
        return weighted_sum / weight

    return {
        "tests": total_tests,
        "latency_ms": weighted("lat_ms"),
        "download_kbps": weighted("d_kbps"),
        "upload_kbps": weighted("u_kbps"),
    }


def compute_state_rows(path: Path, places: list[dict]) -> list[dict]:
    wanted: dict[str, list[str]] = {}
    for place in places:
        lat, lon = place.get("lat"), place.get("lon")
        if lat is None or lon is None:
            continue
        wanted[place["geoid"]] = tiles_within_radius(lat, lon)
    all_quadkeys = {quadkey for quadkeys in wanted.values() for quadkey in quadkeys}
    tiles = read_tiles(path, all_quadkeys)
    rows = []
    for geoid, quadkeys in wanted.items():
        place_tiles = [tiles[quadkey] for quadkey in quadkeys if quadkey in tiles]
        summary = aggregate_place(place_tiles)
        if summary is None:
            continue
        rows.append({"geoid": geoid, **summary})
    return sorted(rows, key=lambda row: row["geoid"])
