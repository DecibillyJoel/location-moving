"""Supported state metadata and state list parsing."""
from __future__ import annotations

STATE_META: dict[str, dict[str, str]] = {
    "AL": {"name": "Alabama", "fips": "01", "osm_slug": "alabama"},
    "AK": {"name": "Alaska", "fips": "02", "osm_slug": "alaska"},
    "AZ": {"name": "Arizona", "fips": "04", "osm_slug": "arizona"},
    "AR": {"name": "Arkansas", "fips": "05", "osm_slug": "arkansas"},
    "CA": {"name": "California", "fips": "06", "osm_slug": "california"},
    "CO": {"name": "Colorado", "fips": "08", "osm_slug": "colorado"},
    "CT": {"name": "Connecticut", "fips": "09", "osm_slug": "connecticut"},
    "DE": {"name": "Delaware", "fips": "10", "osm_slug": "delaware"},
    "DC": {"name": "District of Columbia", "fips": "11", "osm_slug": "district-of-columbia"},
    "FL": {"name": "Florida", "fips": "12", "osm_slug": "florida"},
    "GA": {"name": "Georgia", "fips": "13", "osm_slug": "georgia"},
    "HI": {"name": "Hawaii", "fips": "15", "osm_slug": "hawaii"},
    "ID": {"name": "Idaho", "fips": "16", "osm_slug": "idaho"},
    "IL": {"name": "Illinois", "fips": "17", "osm_slug": "illinois"},
    "IN": {"name": "Indiana", "fips": "18", "osm_slug": "indiana"},
    "IA": {"name": "Iowa", "fips": "19", "osm_slug": "iowa"},
    "KS": {"name": "Kansas", "fips": "20", "osm_slug": "kansas"},
    "KY": {"name": "Kentucky", "fips": "21", "osm_slug": "kentucky"},
    "LA": {"name": "Louisiana", "fips": "22", "osm_slug": "louisiana"},
    "ME": {"name": "Maine", "fips": "23", "osm_slug": "maine"},
    "MD": {"name": "Maryland", "fips": "24", "osm_slug": "maryland"},
    "MA": {"name": "Massachusetts", "fips": "25", "osm_slug": "massachusetts"},
    "MI": {"name": "Michigan", "fips": "26", "osm_slug": "michigan"},
    "MN": {"name": "Minnesota", "fips": "27", "osm_slug": "minnesota"},
    "MS": {"name": "Mississippi", "fips": "28", "osm_slug": "mississippi"},
    "MO": {"name": "Missouri", "fips": "29", "osm_slug": "missouri"},
    "MT": {"name": "Montana", "fips": "30", "osm_slug": "montana"},
    "NE": {"name": "Nebraska", "fips": "31", "osm_slug": "nebraska"},
    "NV": {"name": "Nevada", "fips": "32", "osm_slug": "nevada"},
    "NH": {"name": "New Hampshire", "fips": "33", "osm_slug": "new-hampshire"},
    "NJ": {"name": "New Jersey", "fips": "34", "osm_slug": "new-jersey"},
    "NM": {"name": "New Mexico", "fips": "35", "osm_slug": "new-mexico"},
    "NY": {"name": "New York", "fips": "36", "osm_slug": "new-york"},
    "NC": {"name": "North Carolina", "fips": "37", "osm_slug": "north-carolina"},
    "ND": {"name": "North Dakota", "fips": "38", "osm_slug": "north-dakota"},
    "OH": {"name": "Ohio", "fips": "39", "osm_slug": "ohio"},
    "OK": {"name": "Oklahoma", "fips": "40", "osm_slug": "oklahoma"},
    "OR": {"name": "Oregon", "fips": "41", "osm_slug": "oregon"},
    "PA": {"name": "Pennsylvania", "fips": "42", "osm_slug": "pennsylvania"},
    "RI": {"name": "Rhode Island", "fips": "44", "osm_slug": "rhode-island"},
    "SC": {"name": "South Carolina", "fips": "45", "osm_slug": "south-carolina"},
    "SD": {"name": "South Dakota", "fips": "46", "osm_slug": "south-dakota"},
    "TN": {"name": "Tennessee", "fips": "47", "osm_slug": "tennessee"},
    "TX": {"name": "Texas", "fips": "48", "osm_slug": "texas"},
    "UT": {"name": "Utah", "fips": "49", "osm_slug": "utah"},
    "VT": {"name": "Vermont", "fips": "50", "osm_slug": "vermont"},
    "VA": {"name": "Virginia", "fips": "51", "osm_slug": "virginia"},
    "WA": {"name": "Washington", "fips": "53", "osm_slug": "washington"},
    "WV": {"name": "West Virginia", "fips": "54", "osm_slug": "west-virginia"},
    "WI": {"name": "Wisconsin", "fips": "55", "osm_slug": "wisconsin"},
    "WY": {"name": "Wyoming", "fips": "56", "osm_slug": "wyoming"},
}

DEFAULT_STATE_CODES = ("CT", "DE", "GA", "MD", "NJ", "NC", "PA", "RI", "SC", "TN", "VA")
DEFAULT_STATES_TEXT = ",".join(DEFAULT_STATE_CODES)

STATE_CODES = tuple(STATE_META)
STATE_NAMES = {code: meta["name"] for code, meta in STATE_META.items()}
STATE_FIPS = {code: meta["fips"] for code, meta in STATE_META.items()}
OSM_SLUGS = {code: meta["osm_slug"] for code, meta in STATE_META.items()}


class StateError(ValueError):
    """Raised when a state list is empty or contains an unsupported state."""


def supported_text() -> str:
    return ", ".join(STATE_CODES)


def parse_states(text: str) -> list[str]:
    """Parse a comma-separated state list. Strip, uppercase, deduplicate, and validate."""
    if text is None:
        raise StateError("state list is required")
    if not isinstance(text, str):
        raise StateError("state list must be text")
    parts = text.split(",")
    out: list[str] = []
    for raw in parts:
        part = raw.strip().upper()
        if not part:
            raise StateError(f"state list has an empty entry. Supported states: {supported_text()}")
        if part not in STATE_META:
            raise StateError(
                f"unsupported state: {part}. Supported states: {supported_text()}"
            )
        if part not in out:
            out.append(part)
    if not out:
        raise StateError(f"state list is empty. Supported states: {supported_text()}")
    return out


def state_name(code: str) -> str | None:
    return STATE_NAMES.get(str(code or "").upper())
