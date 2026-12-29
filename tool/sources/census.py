"""Census ACS place data and the Census Gazetteer place centroid file."""
from __future__ import annotations

import csv
import io
import math
import zipfile
from pathlib import Path

import requests

from tool import files, net
from tool import states as state_meta

ACS_YEAR = "2024"
ACS_URL = "https://api.census.gov/data/{year}/acs/acs5"
GAZETTEER_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/"
    "2024_Gaz_place_national.zip"
)
ACS_VARIABLES = "NAME,B01003_001E,B25064_001E,B19013_001E,B01002_001E"
STATE_FIPS = dict(state_meta.STATE_FIPS)


def _number(value) -> float | None:
    if value is None:
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number < 0:
        return None
    return number


def fetch_places(state_fips: str, key: str, http=None) -> list[dict]:
    if http is None:
        http = requests.get
    params = {
        "get": ACS_VARIABLES,
        "for": "place:*",
        "in": f"state:{state_fips}",
        "key": key,
    }
    response = net.request_with_retry(
        ACS_URL.format(year=ACS_YEAR),
        http=http,
        kwargs={"params": params, "timeout": 120},
        attempts=3,
        label="Census API request",
        secrets=(key,),
    )
    try:
        rows = response.json()
    except ValueError:
        raise RuntimeError(
            "Census API returned a non-JSON response. Check that CENSUS_API_KEY is valid and active."
        ) from None
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], list):
        raise RuntimeError("Census API returned an unexpected response")
    header = rows[0]
    idx = {name: i for i, name in enumerate(header)}
    required = ("NAME", "B01003_001E", "B25064_001E", "B19013_001E", "B01002_001E", "state", "place")
    if any(name not in idx for name in required):
        raise RuntimeError("Census API response is missing expected columns")
    out = []
    for row in rows[1:]:
        if not isinstance(row, list):
            continue
        population = _number(row[idx["B01003_001E"]])
        out.append(
            {
                "geoid": f"{row[idx['state']]}{row[idx['place']]}",
                "name": row[idx["NAME"]],
                "population": int(population) if population is not None else None,
                "median_rent": _number(row[idx["B25064_001E"]]),
                "median_income": _number(row[idx["B19013_001E"]]),
                "median_age": _number(row[idx["B01002_001E"]]),
            }
        )
    return out


def load_gazetteer(cache_path: Path, http=None) -> dict[str, tuple[float, float, float | None]]:
    cache_path = Path(cache_path)
    if cache_path.exists() and cache_path.stat().st_size > 0:
        out: dict[str, tuple[float, float, float | None]] = {}
        try:
            with cache_path.open(newline="", encoding="utf-8") as handle:
                for row in csv.DictReader(handle):
                    area = row.get("land_sqmi")
                    out[row["geoid"]] = (
                        float(row["lat"]),
                        float(row["lon"]),
                        float(area) if area not in (None, "") else None,
                    )
        except (OSError, KeyError, TypeError, ValueError):
            out = {}
        if out:
            return out

    if http is None:
        http = requests.get
    response = net.request_with_retry(
        GAZETTEER_URL,
        http=http,
        kwargs={"timeout": 300},
        attempts=3,
        label="Census Gazetteer download",
    )
    try:
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            name = next(n for n in archive.namelist() if n.endswith(".txt"))
            text = archive.read(name).decode("utf-8", errors="replace")
    except (zipfile.BadZipFile, StopIteration, KeyError, ValueError) as exc:
        raise RuntimeError(f"Census Gazetteer archive is invalid: {type(exc).__name__}") from None

    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    out = {}
    rows = []
    for raw in reader:
        row = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
        geoid = row.get("GEOID")
        if not geoid:
            continue
        try:
            lat = float(row["INTPTLAT"])
            lon = float(row["INTPTLONG"])
            land = row.get("ALAND_SQMI")
            land_sqmi = float(land) if land not in (None, "") else None
        except (KeyError, TypeError, ValueError):
            continue
        if not (math.isfinite(lat) and math.isfinite(lon)):
            continue
        if land_sqmi is not None and not math.isfinite(land_sqmi):
            land_sqmi = None
        out[geoid] = (lat, lon, land_sqmi)
        rows.append({"geoid": geoid, "lat": lat, "lon": lon, "land_sqmi": land_sqmi})

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["geoid", "lat", "lon", "land_sqmi"])
    writer.writeheader()
    writer.writerows(rows)
    files.atomic_write_text(cache_path, buffer.getvalue())
    return out
