"""FBI Crime Data Explorer agency list and violent crime rates."""
from __future__ import annotations

import math
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from tool import net
from tool.geo import haversine_km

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
OFFENSE_CODES = {"violent": "V", "property": "P"}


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


def _get_json(url: str, params: dict, http, attempts: int = 4, sleep=None):
    sleep = sleep or time.sleep
    response = net.request_with_retry(
        url,
        http=http,
        kwargs={"params": params, "timeout": 120},
        attempts=attempts,
        label="FBI Crime Data Explorer request",
        sleep=sleep,
    )
    try:
        return response.json()
    except ValueError:
        raise RuntimeError("FBI Crime Data Explorer returned invalid JSON") from None


def fetch_agencies(state_abbr: str, key: str, http=None) -> list[dict]:
    if http is None:
        with requests.Session() as session:
            return _fetch_agencies(state_abbr, key, session.get)
    return _fetch_agencies(state_abbr, key, http)


def _fetch_agencies(state_abbr: str, key: str, http) -> list[dict]:
    url = f"{CDE}/agency/byStateAbbr/{state_abbr}"
    out = []
    for attempt in range(3):
        data = _get_json(url, {"API_KEY": key}, http)
        out = []
        if not isinstance(data, dict):
            raise RuntimeError("FBI Crime Data Explorer returned an unexpected response")
        for agencies in data.values():
            if not isinstance(agencies, list):
                continue
            for agency in agencies:
                if not isinstance(agency, dict):
                    continue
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
        if out or attempt == 2:
            break
    if not out:
        raise RuntimeError(f"FBI Crime Data Explorer returned no agencies for {state_abbr}")
    return out


def fetch_offenses(
    ori: str,
    agency_name: str,
    year: int,
    key: str,
    kind: str = "violent",
    http=None,
    attempts: int = 4,
) -> dict:
    if kind not in OFFENSE_CODES:
        raise ValueError(f"unknown offense kind: {kind}")
    params = {
        "from": f"01-{year}",
        "to": f"12-{year}",
        "type": "counts",
        "API_KEY": key,
    }
    url = f"{CDE}/summarized/agency/{ori}/{OFFENSE_CODES[kind]}"
    if http is None:
        with requests.Session() as session:
            data = _get_json(url, params, session.get, attempts=attempts)
    else:
        data = _get_json(url, params, http, attempts=attempts)
    if not isinstance(data, dict):
        raise RuntimeError("FBI Crime Data Explorer returned an unexpected response")
    actuals = (data.get("offenses") or {}).get("actuals") or {}
    monthly = actuals.get(f"{agency_name} Offenses")
    if monthly is None:
        matches = [v for k, v in actuals.items() if k.endswith(" Offenses")]
        monthly = matches[0] if matches else {}
    if not isinstance(monthly, dict):
        monthly = {}
    numeric = []
    for value in monthly.values():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if not math.isfinite(value) or value < 0:
            continue
        numeric.append(value)
    total = int(sum(numeric)) if numeric else None
    months_reported = len(numeric)

    populations = (data.get("populations") or {}).get("population") or {}
    agency_population = populations.get(agency_name) or {}
    if not isinstance(agency_population, dict):
        agency_population = {}
    values = [
        value
        for value in agency_population.values()
        if isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    ]
    population = int(max(values)) if values else 0
    rate = total / population * 100000 if population > 0 and total is not None else None
    participated_map = (data.get("populations") or {}).get("participated_population") or {}
    participated_months = participated_map.get(agency_name) or {}
    if not isinstance(participated_months, dict):
        participated_months = {}
    participated_values = [
        value
        for value in participated_months.values()
        if isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    ]
    participated_population = int(max(participated_values)) if participated_values else None
    return {
        "violent_crimes": total,
        "agency_population": population,
        "violent_rate": rate,
        "months_reported": months_reported,
        "participated_population": participated_population,
    }


def fetch_violent(
    ori: str, agency_name: str, year: int, key: str, http=None, attempts: int = 4
) -> dict:
    return fetch_offenses(
        ori, agency_name, year, key, kind="violent", http=http, attempts=attempts
    )


def fetch_property(
    ori: str, agency_name: str, year: int, key: str, http=None, attempts: int = 4
) -> dict:
    return fetch_offenses(
        ori, agency_name, year, key, kind="property", http=http, attempts=attempts
    )


def fetch_offenses_many(
    agency_names: dict[str, str],
    year: int,
    key: str,
    kind: str = "violent",
    http=None,
    workers: int = 6,
    rounds: int = 4,
) -> dict[str, dict]:
    """Fetch rates for many ORIs in small parallel rounds. Failed ORIs are omitted."""
    if kind not in OFFENSE_CODES:
        raise ValueError(f"unknown offense kind: {kind}")
    if http is None:
        with requests.Session() as session:
            return _fetch_offenses_many(
                agency_names, year, key, kind, session.get, workers, rounds
            )
    return _fetch_offenses_many(agency_names, year, key, kind, http, workers, rounds)


def _fetch_offenses_many(
    agency_names: dict[str, str],
    year: int,
    key: str,
    kind: str,
    http,
    workers: int,
    rounds: int,
) -> dict[str, dict]:
    pending = sorted(agency_names)
    results: dict[str, dict] = {}
    workers = max(1, min(int(workers), 8))
    for round_index in range(max(1, int(rounds))):
        if not pending:
            break

        def one(ori):
            try:
                return ori, fetch_offenses(
                    ori,
                    agency_names[ori],
                    year,
                    key,
                    kind=kind,
                    http=http,
                    attempts=1,
                ), True
            except net.HttpRequestError as exc:
                return ori, None, exc.retryable
            except Exception:
                return ori, None, False

        with ThreadPoolExecutor(max_workers=workers) as pool:
            outcomes = list(pool.map(one, pending))
        pending = []
        for ori, result, retryable in outcomes:
            if result is not None:
                results[ori] = result
            elif retryable:
                pending.append(ori)
        if pending and round_index < int(rounds) - 1:
            time.sleep(net.backoff_delay(round_index, base=1.0, cap=10.0, rand=random.random))
    return results


def fetch_violent_many(
    agency_names: dict[str, str],
    year: int,
    key: str,
    http=None,
    workers: int = 6,
    rounds: int = 4,
) -> dict[str, dict]:
    return fetch_offenses_many(
        agency_names,
        year,
        key,
        kind="violent",
        http=http,
        workers=workers,
        rounds=rounds,
    )


def fetch_property_many(
    agency_names: dict[str, str],
    year: int,
    key: str,
    http=None,
    workers: int = 6,
    rounds: int = 4,
) -> dict[str, dict]:
    return fetch_offenses_many(
        agency_names,
        year,
        key,
        kind="property",
        http=http,
        workers=workers,
        rounds=rounds,
    )


def _placeholder_county(normalized: str) -> bool:
    return normalized in {"UNMAPPED", "NOT SPECIFIED", ""} or normalized.endswith(" REGION")


def _in_county(agency: dict, county: str | None) -> bool:
    if not county:
        return True
    agency_county = normalize_county(agency.get("counties", ""))
    if not agency_county:
        return True
    return agency_county == county or _placeholder_county(agency_county)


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
            matches = []
            for a in agencies:
                if a.get("agency_type") not in types:
                    continue
                agency_county = normalize_county(a.get("counties", ""))
                if agency_county == county:
                    matches.append(a)
                elif scope == "state_police" and _placeholder_county(agency_county):
                    matches.append(a)
            if matches:
                return {**matches[0], "crime_scope": scope}

    return None
