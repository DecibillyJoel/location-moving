"""HUD Fair Market Rent by county from the HUD User API."""
from __future__ import annotations

import math

import requests

from tool import net

URL = "https://www.huduser.gov/hudapi/public/fmr/statedata/{state}"


def _money(value) -> float | None:
    if value is None:
        return None
    try:
        number = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number < 0:
        return None
    return number


def fetch_state_fmr(state: str, key: str, http=None) -> list[dict]:
    if http is None:
        http = requests.get
    response = net.request_with_retry(
        URL.format(state=state),
        http=http,
        kwargs={"headers": {"Authorization": f"Bearer {key}"}, "timeout": 120},
        attempts=2,
        label="HUD API request",
        secrets=(key,),
    )
    try:
        payload = response.json() or {}
    except ValueError:
        raise RuntimeError("HUD API returned invalid JSON") from None
    if not isinstance(payload, dict):
        raise RuntimeError("HUD API returned an unexpected response")
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        data = {}
    year = str(data.get("year") or "")
    rows = []
    for county in data.get("counties") or []:
        if not isinstance(county, dict):
            continue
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
