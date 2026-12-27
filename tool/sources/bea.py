"""BEA Regional Price Parities by state (table SARPP, line code 1)."""
from __future__ import annotations

import time

import requests

URL = "https://apps.bea.gov/api/data"
PART_LINES = {"2": "goods", "4": "utilities", "5": "services_other"}


def fetch_state_rpp(key: str, year: str = "2024", http=requests.get) -> list[dict]:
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
    response = http(URL, params=params, timeout=120)
    try:
        response.raise_for_status()
    except Exception as exc:
        status = getattr(response, "status_code", "error")
        raise RuntimeError(f"BEA API request failed: HTTP {status}") from None
    payload = response.json().get("BEAAPI", {})
    results = payload.get("Results")
    error = payload.get("Error") or (results.get("Error") if isinstance(results, dict) else None)
    if error:
        raise RuntimeError(f"BEA API error: {error}")
    data = results.get("Data", []) if isinstance(results, dict) else []
    latest: dict[str, dict] = {}
    for row in data:
        state = row["GeoName"]
        year = str(row["TimePeriod"])
        value = float(str(row["DataValue"]).replace(",", ""))
        if state not in latest or year > latest[state]["year"]:
            latest[state] = {"state": state, "rpp": value, "year": year}
    return list(latest.values())


def _parse_value(raw) -> float | None:
    if raw is None:
        return None
    try:
        return float(str(raw).replace(",", ""))
    except ValueError:
        return None


def _get_rows(params: dict, key: str, http, sleep, attempts: int = 5) -> list[dict]:
    query = {
        "UserID": key,
        "method": "GetData",
        "datasetname": "Regional",
        "ResultFormat": "JSON",
        **params,
    }
    last_status = None
    for _ in range(attempts):
        response = http(URL, params=query, timeout=120)
        status = getattr(response, "status_code", 200)
        if status >= 500:
            last_status = status
            sleep(2)
            continue
        try:
            response.raise_for_status()
        except Exception:
            raise RuntimeError(f"BEA API request failed: HTTP {status}") from None
        payload = response.json().get("BEAAPI", {})
        results = payload.get("Results")
        error = payload.get("Error") or (results.get("Error") if isinstance(results, dict) else None)
        if error:
            raise RuntimeError(f"BEA API error: {error}")
        if isinstance(results, dict):
            return results.get("Data") or []
        last_status = status
        sleep(2)
    raise RuntimeError(f"BEA API request failed after {attempts} attempts: HTTP {last_status}")


def fetch_rpp_parts(
    key: str, states: list[str], http=requests.get, year: str = "2024", sleep=time.sleep
) -> list[dict]:
    """Fetch Goods, Utilities, and Services: Other parities for metros, state portions, and states."""
    specs = [("MARPP", "msa", "MSA")]
    specs += [("PARPP", "portion", f"{state}999") for state in states]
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
                geo_fips = str(row.get("GeoFips") or "").strip()
                if not geo_fips:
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
                entry["name"] = row.get("GeoName")
                entry["year"] = str(row.get("TimePeriod") or year)
                entry[field] = _parse_value(row.get("DataValue"))
    return sorted(parts.values(), key=lambda row: (row["level"], row["geo_fips"]))
