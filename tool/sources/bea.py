"""BEA Regional Price Parities by state (table SARPP, line code 1)."""
from __future__ import annotations

import math
import time

import requests

from tool import net

URL = "https://apps.bea.gov/api/data"
PART_LINES = {"2": "goods", "4": "utilities", "5": "services_other"}


def _parse_value(raw) -> float | None:
    if raw is None:
        return None
    try:
        value = float(str(raw).replace(",", ""))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return value


def _payload_data(response) -> tuple[list[dict], str | None]:
    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError("BEA API returned invalid JSON") from None
    if not isinstance(payload, dict):
        raise RuntimeError("BEA API returned an unexpected response")
    body = payload.get("BEAAPI", {})
    if not isinstance(body, dict):
        body = {}
    results = body.get("Results")
    error = body.get("Error") or (results.get("Error") if isinstance(results, dict) else None)
    if error:
        detail = net.clean_text(str(error), 200) or "API error"
        raise RuntimeError(f"BEA API error: {detail}")
    if isinstance(results, dict):
        data = results.get("Data") or []
        return (data if isinstance(data, list) else []), None
    return [], "no results"


def _get_rows(
    params: dict, key: str, http, sleep, attempts: int = 4
) -> list[dict]:
    query = {
        "UserID": key,
        "method": "GetData",
        "datasetname": "Regional",
        "ResultFormat": "JSON",
        **params,
    }
    response = net.request_with_retry(
        URL,
        http=http,
        kwargs={"params": query, "timeout": 120},
        attempts=attempts,
        label="BEA API request",
        sleep=sleep,
        secrets=(key,),
    )
    rows, _ = _payload_data(response)
    return rows


def fetch_state_rpp(key: str, year: str = "2024", http=None, sleep=None) -> list[dict]:
    if http is None:
        http = requests.get
    sleep = sleep or time.sleep
    params = {
        "UserID": key,
        "method": "GetData",
        "datasetname": "Regional",
        "TableName": "SARPP",
        "LineCode": "1",
        "GeoFIPS": "STATE",
        "Year": year,
        "ResultFormat": "JSON",
    }
    response = net.request_with_retry(
        URL,
        http=http,
        kwargs={"params": params, "timeout": 120},
        attempts=3,
        label="BEA API request",
        sleep=sleep,
        secrets=(key,),
    )
    data, _ = _payload_data(response)
    latest: dict[str, dict] = {}
    for row in data:
        if not isinstance(row, dict):
            continue
        state = row.get("GeoName")
        period = row.get("TimePeriod")
        value = _parse_value(row.get("DataValue"))
        if not state or not period or value is None:
            continue
        period_text = str(period)
        if state not in latest or period_text > latest[state]["year"]:
            latest[state] = {"state": state, "rpp": value, "year": period_text}
    return list(latest.values())


def fetch_rpp_parts(
    key: str, states: list[str], http=None, year: str = "2024", sleep=None
) -> list[dict]:
    """Fetch Goods, Utilities, and Services: Other parities for metros, state portions, and states."""
    if http is None:
        http = requests.get
    sleep = sleep or time.sleep
    state_prefixes = {str(state).strip().zfill(2) for state in states}
    specs = [("MARPP", "msa", "MSA")]
    specs += [("PARPP", "portion", f"{str(state).strip().zfill(2)}999") for state in states]
    specs.append(("SARPP", "state", "STATE"))
    parts: dict[tuple[str, str], dict] = {}
    for table, level, geofips in specs:
        for line, field in PART_LINES.items():
            rows = _get_rows(
                {"TableName": table, "LineCode": line, "GeoFIPS": geofips, "Year": year},
                key,
                http,
                sleep,
            )
            for row in rows:
                if not isinstance(row, dict):
                    continue
                geo_fips = str(row.get("GeoFips") or "").strip()
                if not geo_fips:
                    continue
                if level != "msa" and state_prefixes and geo_fips[:2] not in state_prefixes:
                    continue
                entry = parts.setdefault(
                    (level, geo_fips),
                    {
                        "geo_fips": geo_fips,
                        "level": level,
                        "name": None,
                        "goods": None,
                        "utilities": None,
                        "services_other": None,
                        "year": None,
                    },
                )
                entry["name"] = net.clean_text(row.get("GeoName"), 200)
                entry["year"] = str(row.get("TimePeriod") or year)
                entry[field] = _parse_value(row.get("DataValue"))
    return sorted(parts.values(), key=lambda row: (row["level"], row["geo_fips"]))
