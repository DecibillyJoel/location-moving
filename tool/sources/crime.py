"""FBI Crime Data Explorer agency list and violent crime rates."""
from __future__ import annotations

import re

import requests

from tool.coast import haversine_km

CDE = "https://api.usa.gov/crime/fbi/cde"
CITY_TYPES = {"City", "Town", "Borough", "Township", "Village"}
COUNTY_TYPES = {"County"}
STATE_TYPES = {"State Police"}
PLACE_SUFFIXES = (
    "home rule municipality",
    "municipality",
    "city",
    "borough",
    "town",
    "township",
    "village",
    "cdp",
)
AGENCY_CUT_WORDS = ("police", "bureau", "sheriff", "department", "constable")


def _strip_suffixes(text: str) -> str:
    changed = True
    while changed:
        changed = False
        for suffix in PLACE_SUFFIXES:
            if text.endswith(" " + suffix):
                text = text[: -(len(suffix) + 1)].strip()
                changed = True
    return text


def _clean(text: str) -> str:
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return " ".join(text.split())


def place_key(place_name: str) -> str:
    """Normalized place name: 'East Stroudsburg borough, Pennsylvania' -> 'east stroudsburg'."""
    part = _clean(place_name.split(",")[0])
    return _strip_suffixes(part)


def agency_key(agency_name: str) -> str:
    """City name inside an agency name: 'Penn Township Police Department' -> 'penn'."""
    text = _clean(agency_name)
    words = text.split()
    cut = len(words)
    for index, word in enumerate(words):
        if word in AGENCY_CUT_WORDS:
            cut = index
            break
    return _strip_suffixes(" ".join(words[:cut]))


def normalize_county(name: str) -> str:
    text = (name or "").strip().lower()
    if text.endswith(" county"):
        text = text[: -len(" county")]
    if text.endswith(" parish"):
        text = text[: -len(" parish")]
    return text.upper().strip()


def fetch_agencies(state_abbr: str, key: str, http=requests.get) -> list[dict]:
    response = http(
        f"{CDE}/agency/byStateAbbr/{state_abbr}", params={"API_KEY": key}, timeout=120
    )
    response.raise_for_status()
    data = response.json()
    out = []
    for agencies in data.values():
        for agency in agencies:
            out.append(
                {
                    "ori": agency.get("ori"),
                    "agency_name": agency.get("agency_name"),
                    "agency_type": agency.get("agency_type_name"),
                    "latitude": agency.get("latitude"),
                    "longitude": agency.get("longitude"),
                    "counties": agency.get("counties") or "",
                }
            )
    return out


def fetch_violent(
    ori: str, agency_name: str, year: int, key: str, http=requests.get
) -> dict:
    params = {
        "from": f"01-{year}",
        "to": f"12-{year}",
        "type": "counts",
        "API_KEY": key,
    }
    response = http(f"{CDE}/summarized/agency/{ori}/V", params=params, timeout=120)
    response.raise_for_status()
    data = response.json()
    actuals = (data.get("offenses") or {}).get("actuals") or {}
    monthly = actuals.get(f"{agency_name} Offenses")
    if monthly is None:
        matches = [v for k, v in actuals.items() if k.endswith(" Offenses")]
        monthly = matches[0] if matches else {}
    violent = int(sum(v for v in monthly.values() if isinstance(v, (int, float))))

    populations = (data.get("populations") or {}).get("population") or {}
    agency_population = populations.get(agency_name) or {}
    values = [v for v in agency_population.values() if isinstance(v, (int, float))]
    population = int(max(values)) if values else 0
    rate = violent / population * 100000 if population else None
    return {
        "violent_crimes": violent,
        "agency_population": population,
        "violent_rate": rate,
    }


def _in_county(agency: dict, county: str | None) -> bool:
    if not county:
        return True
    agency_county = normalize_county(agency.get("counties", ""))
    return not agency_county or agency_county == county


def match_agency(
    place_name: str,
    lat: float,
    lon: float,
    agencies: list[dict],
    county_name: str | None = None,
) -> dict | None:
    """Return an agency dict with a crime_scope of city, county, or state_police, or None."""
    county = normalize_county(county_name) if county_name else None
    key = place_key(place_name)

    if key:
        city = [
            a
            for a in agencies
            if a.get("agency_type") in CITY_TYPES
            and a.get("latitude") is not None
            and a.get("longitude") is not None
            and agency_key(a["agency_name"]) == key
            and _in_county(a, county)
        ]
        if city:
            best = min(city, key=lambda a: haversine_km(lat, lon, a["latitude"], a["longitude"]))
            return {**best, "crime_scope": "city"}

    if county:
        for types, scope in ((COUNTY_TYPES, "county"), (STATE_TYPES, "state_police")):
            matches = [
                a
                for a in agencies
                if a.get("agency_type") in types and normalize_county(a.get("counties", "")) == county
            ]
            if matches:
                return {**matches[0], "crime_scope": scope}

    return None
