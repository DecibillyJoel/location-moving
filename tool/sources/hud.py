"""HUD Fair Market Rent by county from the HUD User API."""
from __future__ import annotations

import requests

URL = "https://www.huduser.gov/hudapi/public/fmr/statedata/{state}"


def _money(value) -> float | None:
    if value is None:
        return None
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


def fetch_state_fmr(state: str, key: str, http=requests.get) -> list[dict]:
    response = http(URL.format(state=state), headers={"Authorization": f"Bearer {key}"}, timeout=120)
    try:
        response.raise_for_status()
    except Exception:
        status = getattr(response, "status_code", "error")
        raise RuntimeError(f"HUD API request failed: HTTP {status}") from None
    data = (response.json() or {}).get("data") or {}
    year = str(data.get("year") or "")
    rows = []
    for county in data.get("counties") or []:
        fips = str(county.get("fips_code") or "")[:5]
        if not fips:
            continue
        rows.append(
            {
                "county_fips": fips,
                "state": state,
                "fmr_1br": _money(county.get("One-Bedroom")),
                "fmr_2br": _money(county.get("Two-Bedroom")),
                "year": year,
            }
        )
    if not rows:
        raise RuntimeError(f"HUD FMR returned no counties for {state}")
    return rows
