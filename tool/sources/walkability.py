"""EPA National Walkability Index state-wide block group query (keyless ArcGIS)."""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor

import requests

from tool import net

URL = "https://geodata.epa.gov/arcgis/rest/services/OA/WalkabilityIndex/MapServer/0/query"
PAGE_SIZE = 1000
WORKERS = 16


def _value(raw) -> float | None:
    """EPA marks missing transit values with a negative sentinel."""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


def _fetch_page(
    state_fips: str, offset: int, http, attempts: int = 3, sleep=None
) -> tuple[list[dict], bool]:
    params = {
        "where": f"STATEFP='{state_fips}'",
        "outFields": "GEOID20,NatWalkInd,D4A,D4C",
        "orderByFields": "GEOID20 ASC",
        "returnGeometry": "false",
        "f": "json",
        "resultOffset": offset,
        "resultRecordCount": PAGE_SIZE,
    }
    response = net.request_with_retry(
        URL,
        http=http,
        kwargs={"params": params, "timeout": 180},
        attempts=attempts,
        label="EPA walkability request",
        sleep=sleep,
    )
    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError("EPA walkability returned invalid JSON") from None
    if not isinstance(payload, dict):
        raise RuntimeError("EPA walkability returned an unexpected response")
    if payload.get("error"):
        detail = net.clean_text(str(payload["error"]), 200) or "query error"
        raise RuntimeError(f"EPA walkability query failed: {detail}")
    features = payload.get("features") or []
    if not isinstance(features, list):
        features = []
    return features, bool(payload.get("exceededTransferLimit"))


def _rows(features: list[dict]) -> list[dict]:
    rows = []
    for feature in features:
        if not isinstance(feature, dict):
            continue
        attributes = feature.get("attributes") or {}
        score = attributes.get("NatWalkInd")
        geoid = attributes.get("GEOID20")
        if score is None or not geoid:
            continue
        try:
            score_value = float(score)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(score_value):
            continue
        rows.append(
            {
                "geoid": geoid,
                "nat_walk_ind": score_value,
                "transit_dist_m": _value(attributes.get("D4A")),
                "transit_freq": _value(attributes.get("D4C")),
            }
        )
    return rows


def fetch_state_block_groups(
    state_fips: str, http=None, workers: int = WORKERS
) -> list[dict]:
    if http is None:
        http = requests.get
    rows = []
    first, exceeded = _fetch_page(state_fips, 0, http)
    rows.extend(_rows(first))
    if len(first) < PAGE_SIZE and not exceeded:
        return rows
    offset = PAGE_SIZE
    batch = max(1, int(workers))
    while True:
        offsets = [offset + i * PAGE_SIZE for i in range(batch)]
        with ThreadPoolExecutor(max_workers=batch) as pool:
            pages = list(pool.map(lambda off: _fetch_page(state_fips, off, http), offsets))
        more = False
        for index, (features, page_exceeded) in enumerate(pages):
            rows.extend(_rows(features))
            if features or page_exceeded:
                more = True
            if len(features) >= PAGE_SIZE or page_exceeded:
                more = True
        # Stop when the batch has fewer than the batch size of non-empty trailing pages.
        last_nonempty = max(
            (index for index, (features, page_exceeded) in enumerate(pages) if features or page_exceeded),
            default=-1,
        )
        if last_nonempty == -1:
            break
        batch = last_nonempty + 1
        offset += last_nonempty * PAGE_SIZE + PAGE_SIZE
        if not more:
            break
        # Continue only when the last fetched page in the batch may have more rows.
        last_features, last_exceeded = pages[last_nonempty]
        if len(last_features) < PAGE_SIZE and not last_exceeded:
            break
    return rows
