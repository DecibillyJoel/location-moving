"""BEA Regional Price Parities by state (table SARPP, line code 1)."""
from __future__ import annotations

import requests

URL = "https://apps.bea.gov/api/data"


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
