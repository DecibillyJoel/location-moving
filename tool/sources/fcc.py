"""FCC Broadband Data Collection fixed broadband summary by place."""
from __future__ import annotations

import csv
import io
import math
import re
import zipfile

import requests

from tool import net

BASE_URL = "https://broadbandmap.fcc.gov/api/public/map"
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
BIZ_RES_ORDER = {"R": 0, "X": 1, "B": 2}
WIRED_TECHNOLOGY = "Cable/Fiber"
REQUIRED = (
    "area_data_type",
    "geography_type",
    "geography_id",
    "biz_res",
    "technology",
    "speed_02_02",
    "speed_100_20",
)


def _get(url: str, username: str, hash_value: str, http) -> requests.Response:
    headers = {"username": username, "hash_value": hash_value}
    return net.request_with_retry(
        url,
        http=http,
        kwargs={"headers": headers, "timeout": 180},
        attempts=2,
        label="FCC API request",
        secrets=(username, hash_value),
    )


def _json(response):
    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError("FCC API returned invalid JSON") from None
    if payload is None:
        raise RuntimeError("FCC API returned an empty response")
    return payload


def _walk_dicts(value) -> list[dict]:
    """Collect every dict nested inside a JSON value."""
    if isinstance(value, dict):
        found = [value]
        for item in value.values():
            found.extend(_walk_dicts(item))
        return found
    if isinstance(value, list):
        found = []
        for item in value:
            found.extend(_walk_dicts(item))
        return found
    return []


def latest_as_of_date(username: str, hash_value: str, http=None) -> str:
    """Return the newest availability as-of date; ignore challenge dates."""
    if http is None:
        http = requests.get
    response = _get(f"{BASE_URL}/listAsOfDates", username, hash_value, http)
    payload = _json(response)
    entries = [e for e in _walk_dicts(payload) if e.get("as_of_date")]
    typed = [e for e in entries if e.get("data_type")]
    if typed:
        dates = [e["as_of_date"] for e in typed if e.get("data_type") == "availability"]
    else:
        dates = [e["as_of_date"] for e in entries]
    if not dates:
        dates = DATE_RE.findall(str(payload))
    if not dates:
        raise RuntimeError("FCC API returned no as-of dates")
    return max(str(date) for date in dates)


def list_state_files(
    as_of_date: str, username: str, hash_value: str, http=None
) -> dict[str, int]:
    """Return {state_fips: file_id} for the fixed broadband place summary files."""
    if http is None:
        http = requests.get
    response = _get(
        f"{BASE_URL}/downloads/listAvailabilityData/{as_of_date}", username, hash_value, http
    )
    files = {}
    for entry in _walk_dicts(_json(response)):
        name = str(entry.get("file_name") or "").lower()
        state = str(entry.get("state_fips") or "")
        if "place" not in name or "fixed_broadband_summary" not in name or not state:
            continue
        if entry.get("file_id") is None:
            continue
        files[state.zfill(2)] = entry["file_id"]
    if not files:
        raise RuntimeError(f"FCC API returned no place summary files for {as_of_date}")
    return files


def download_file(file_id: int, username: str, hash_value: str, http=None) -> bytes:
    if http is None:
        http = requests.get
    response = _get(
        f"{BASE_URL}/downloads/downloadFile/availability/{file_id}/1",
        username,
        hash_value,
        http,
    )
    return response.content


def _csv_text(data: bytes) -> str:
    try:
        if data[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                name = next(n for n in archive.namelist() if n.lower().endswith(".csv"))
                return archive.read(name).decode("utf-8-sig")
        return data.decode("utf-8-sig")
    except (zipfile.BadZipFile, StopIteration, KeyError, UnicodeDecodeError, OSError) as exc:
        raise RuntimeError(f"FCC place summary file is invalid: {type(exc).__name__}") from None


def _share(value) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def parse_place_summary(data: bytes) -> list[dict]:
    reader = csv.DictReader(io.StringIO(_csv_text(data)))
    if reader.fieldnames is None or not set(REQUIRED) <= set(reader.fieldnames):
        raise RuntimeError("FCC place summary is missing expected columns")
    picked: dict[str, dict] = {}
    for row in reader:
        if row["area_data_type"] != "Total" or row["geography_type"] != "Census Place":
            continue
        if row["technology"] != WIRED_TECHNOLOGY:
            continue
        raw_geoid = row.get("geography_id")
        if raw_geoid is None or str(raw_geoid).strip().lower() in {"", "none"}:
            continue
        geoid = str(raw_geoid).strip().zfill(7)
        rank = BIZ_RES_ORDER.get(str(row["biz_res"]).strip(), 3)
        if geoid in picked and picked[geoid]["rank"] <= rank:
            continue
        picked[geoid] = {
            "rank": rank,
            "geoid": geoid,
            "wired_share": _share(row["speed_02_02"]),
            "fast_share": _share(row["speed_100_20"]),
        }
    rows = []
    for entry in picked.values():
        if entry["wired_share"] is None and entry["fast_share"] is None:
            continue
        rows.append(
            {
                "geoid": entry["geoid"],
                "wired_share": entry["wired_share"],
                "fast_share": entry["fast_share"],
            }
        )
    return sorted(rows, key=lambda row: row["geoid"])


def fetch_state_places(
    file_id: int, username: str, hash_value: str, http=None
) -> list[dict]:
    return parse_place_summary(download_file(file_id, username, hash_value, http=http))
