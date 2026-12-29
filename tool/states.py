"""Supported state metadata and state list parsing."""
from __future__ import annotations

STATE_META: dict[str, dict[str, str]] = {
    "CT": {"name": "Connecticut", "fips": "09", "osm_slug": "connecticut"},
    "DE": {"name": "Delaware", "fips": "10", "osm_slug": "delaware"},
    "GA": {"name": "Georgia", "fips": "13", "osm_slug": "georgia"},
    "MD": {"name": "Maryland", "fips": "24", "osm_slug": "maryland"},
    "NJ": {"name": "New Jersey", "fips": "34", "osm_slug": "new-jersey"},
    "NC": {"name": "North Carolina", "fips": "37", "osm_slug": "north-carolina"},
    "PA": {"name": "Pennsylvania", "fips": "42", "osm_slug": "pennsylvania"},
    "RI": {"name": "Rhode Island", "fips": "44", "osm_slug": "rhode-island"},
    "SC": {"name": "South Carolina", "fips": "45", "osm_slug": "south-carolina"},
    "TN": {"name": "Tennessee", "fips": "47", "osm_slug": "tennessee"},
    "VA": {"name": "Virginia", "fips": "51", "osm_slug": "virginia"},
}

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
