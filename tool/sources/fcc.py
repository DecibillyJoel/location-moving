"""FCC Broadband Data Collection fixed broadband summary by place."""
from __future__ import annotations

import csv
import io
import re
import zipfile

import requests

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
    try:
        response = http(url, headers=headers, timeout=180)
    except Exception as exc:
        raise RuntimeError(f"FCC API request failed: {type(exc).__name__}") from None
    try:
        response.raise_for_status()
    except Exception:
        status = getattr(response, "status_code", "error")
        raise RuntimeError(f"FCC API request failed: HTTP {status}") from None
    return response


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


def latest_as_of_date(username: str, hash_value: str, http=requests.get) -> str:
    """Return the newest availability as-of date; ignore challenge dates."""
    response = _get(f"{BASE_URL}/listAsOfDates", username, hash_value, http)
    entries = [e for e in _walk_dicts(response.json()) if e.get("as_of_date")]
    typed = [e for e in entries if e.get("data_type")]
    if typed:
        dates = [e["as_of_date"] for e in typed if e.get("data_type") == "availability"]
    else:
        dates = [e["as_of_date"] for e in entries]
    if not dates:
        dates = DATE_RE.findall(str(response.json()))
    if not dates:
        raise RuntimeError("FCC API returned no as-of dates")
    return max(str(date) for date in dates)


def list_state_files(
    as_of_date: str, username: str, hash_value: str, http=requests.get
) -> dict[str, int]:
    """Return {state_fips: file_id} for the fixed broadband place summary files."""
    response = _get(
        f"{BASE_URL}/downloads/listAvailabilityData/{as_of_date}", username, hash_value, http
    )
    files = {}
    for entry in _walk_dicts(response.json()):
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


def download_file(file_id: int, username: str, hash_value: str, http=requests.get) -> bytes:
    response = _get(
        f"{BASE_URL}/downloads/downloadFile/availability/{file_id}/1",
        username,
        hash_value,
        http,
    )
    return response.content


def _csv_text(data: bytes) -> str:
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            name = next(n for n in archive.namelist() if n.lower().endswith(".csv"))
            return archive.read(name).decode("utf-8-sig")
    return data.decode("utf-8-sig")


def _share(value) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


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
        geoid = str(row["geography_id"]).strip().zfill(7)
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
    file_id: int, username: str, hash_value: str, http=requests.get
) -> list[dict]:
    return parse_place_summary(download_file(file_id, username, hash_value, http=http))
