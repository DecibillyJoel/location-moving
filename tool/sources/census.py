"""Census ACS place data and the Census Gazetteer place centroid file."""
from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import requests

ACS_YEAR = "2024"
ACS_URL = "https://api.census.gov/data/{year}/acs/acs5"
GAZETTEER_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/"
    "2024_Gaz_place_national.zip"
)
ACS_VARIABLES = "NAME,B01003_001E,B25064_001E,B19013_001E,B01002_001E"
STATE_FIPS = {
    "CT": "09",
    "DE": "10",
    "GA": "13",
    "MD": "24",
    "NJ": "34",
    "NC": "37",
    "PA": "42",
    "RI": "44",
    "SC": "45",
    "TN": "47",
    "VA": "51",
}


def _number(value) -> float | None:
    if value is None:
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    if number < 0:
        return None
    return number


def fetch_places(state_fips: str, key: str, http=requests.get) -> list[dict]:
    params = {
        "get": ACS_VARIABLES,
        "for": "place:*",
        "in": f"state:{state_fips}",
        "key": key,
    }
    response = http(ACS_URL.format(year=ACS_YEAR), params=params, timeout=120)
    try:
        response.raise_for_status()
    except Exception:
        status = getattr(response, "status_code", "error")
        raise RuntimeError(f"Census API request failed: HTTP {status}") from None
    try:
        rows = response.json()
    except ValueError as exc:
        raise RuntimeError(
            "Census API returned a non-JSON response. Check that CENSUS_API_KEY is valid and active."
        ) from exc
    header = rows[0]
    idx = {name: i for i, name in enumerate(header)}
    out = []
    for row in rows[1:]:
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


def load_gazetteer(cache_path: Path, http=requests.get) -> dict[str, tuple[float, float, float | None]]:
    cache_path = Path(cache_path)
    if cache_path.exists():
        out: dict[str, tuple[float, float, float | None]] = {}
        with cache_path.open(encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                area = row.get("land_sqmi")
                out[row["geoid"]] = (
                    float(row["lat"]),
                    float(row["lon"]),
                    float(area) if area not in (None, "") else None,
                )
        return out

    response = http(GAZETTEER_URL, timeout=300)
    response.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        name = next(n for n in archive.namelist() if n.endswith(".txt"))
        text = archive.read(name).decode("utf-8", errors="replace")

    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    out = {}
    rows = []
    for raw in reader:
        row = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
        geoid = row.get("GEOID")
        if not geoid:
            continue
        lat = float(row["INTPTLAT"])
        lon = float(row["INTPTLONG"])
        land = row.get("ALAND_SQMI")
        land_sqmi = float(land) if land not in (None, "") else None
        out[geoid] = (lat, lon, land_sqmi)
        rows.append({"geoid": geoid, "lat": lat, "lon": lon, "land_sqmi": land_sqmi})

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with cache_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["geoid", "lat", "lon", "land_sqmi"])
        writer.writeheader()
        writer.writerows(rows)
    return out
