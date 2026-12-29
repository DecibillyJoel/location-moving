"""Census CBSA delineation crosswalk (county to CBSA) from the Census xlsx file."""
from __future__ import annotations

import io
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

from tool import files, net

URL = "https://www2.census.gov/programs-surveys/metro-micro/geographies/reference-files/2023/delineation-files/list1_2023.xlsx"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
COLUMNS = (
    "CBSA Code",
    "CBSA Title",
    "Metropolitan/Micropolitan Statistical Area",
    "FIPS State Code",
    "FIPS County Code",
)


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(f"{NS}t")) for si in root.findall(f"{NS}si")]


def parse_delineation(data: bytes) -> list[dict]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        shared = _shared_strings(archive)
        sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))

    rows = []
    for row in sheet.iter(f"{NS}row"):
        cells = {}
        for cell in row.findall(f"{NS}c"):
            letters = re.match(r"[A-Z]+", cell.get("r") or "")
            if not letters:
                continue
            value = cell.find(f"{NS}v")
            if value is None:
                continue
            text = value.text or ""
            cells[letters.group(0)] = shared[int(text)] if cell.get("t") == "s" else text
        if cells:
            rows.append(cells)

    header = None
    result = []
    for cells in rows:
        if header is None:
            if "CBSA Code" in cells.values():
                header = {name: col for col, name in cells.items() if name in COLUMNS}
            continue
        if not all(name in header and header[name] in cells for name in COLUMNS):
            continue
        state_fips = cells[header["FIPS State Code"]].strip().zfill(2)
        county_fips = cells[header["FIPS County Code"]].strip().zfill(3)
        result.append(
            {
                "county_fips": state_fips + county_fips,
                "cbsa_code": cells[header["CBSA Code"]].strip(),
                "cbsa_title": cells[header["CBSA Title"]].strip(),
                "cbsa_type": cells[header["Metropolitan/Micropolitan Statistical Area"]].strip(),
            }
        )
    return result


def ensure_delineation(path: Path, http=None) -> Path:
    path = Path(path)
    if path.exists() and path.stat().st_size > 0:
        return path
    if http is None:
        http = requests.get
    path.parent.mkdir(parents=True, exist_ok=True)
    response = net.request_with_retry(
        URL,
        http=http,
        kwargs={"timeout": 120},
        attempts=2,
        label="CBSA delineation download",
    )
    try:
        parse_delineation(response.content)
    except (zipfile.BadZipFile, ET.ParseError, KeyError, IndexError, ValueError) as exc:
        raise RuntimeError(f"CBSA delineation parse failed: {type(exc).__name__}: {exc}") from None
    files.atomic_write_bytes(path, response.content)
    return path


def fetch_counties(path: Path, http=None) -> list[dict]:
    data = ensure_delineation(path, http=http).read_bytes()
    try:
        return parse_delineation(data)
    except (zipfile.BadZipFile, ET.ParseError, KeyError, IndexError, ValueError) as exc:
        raise RuntimeError(f"CBSA delineation parse failed: {type(exc).__name__}: {exc}") from None
