"""Plain text table and CSV output for ranked rows."""
from __future__ import annotations

import csv
from pathlib import Path

COLUMNS = [
    "name",
    "state",
    "population",
    "land_area_sqmi",
    "population_density",
    "median_rent",
    "median_income",
    "median_age",
    "fmr_1br",
    "fmr_2br",
    "rent_source",
    "zillow_rent_1br",
    "zillow_low_1br",
    "zillow_listings_1br",
    "nat_walk_ind",
    "violent_rate",
    "crime_scope",
    "coast_km",
    "cost_index",
    "cost_level",
    "wired_share",
    "fast_share",
    "latency_ms",
    "download_kbps",
    "upload_kbps",
    "tests",
    "coffee",
    "food_drink",
    "shops",
    "fitness",
    "parks",
    "entertainment",
    "nightlife",
    "social",
    "music",
    "gaming",
    "tech",
    "nerd",
    "essentials",
    "grocery_walk_m",
    "pharmacy_walk_m",
    "transit_walk_m",
    "transit_freq",
    "walkability_score",
    "amenities_score",
    "commutability_score",
    "cost_of_living_score",
    "internet_score",
    "demographics_score",
    "crime_score",
    "crime_source",
    "crime_months_reported",
    "crime_web_rate",
    "crime_web_url",
    "crime_flag",
    "property_crime_score",
    "property_rate",
    "property_crime_source",
    "property_crime_months_reported",
    "property_crime_web_rate",
    "property_crime_web_url",
    "property_crime_flag",
    "rent_score",
    "coast_score",
    "well_roundedness_score",
    "total_score",
    "partial",
    "acs_year",
    "crime_year",
]


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.1f}" if abs(value) >= 10 else f"{value:.2f}"
    return str(value)


def format_table(rows: list[dict], columns: list[str] = COLUMNS) -> str:
    if not rows:
        return "(no rows)"
    widths = {
        column: max(len(column), *(len(_cell(row.get(column))) for row in rows))
        for column in columns
    }
    lines = ["  ".join(column.ljust(widths[column]) for column in columns)]
    lines.append("  ".join("-" * widths[column] for column in columns))
    for row in rows:
        lines.append("  ".join(_cell(row.get(column)).ljust(widths[column]) for column in columns))
    return "\n".join(lines)


def write_csv(rows: list[dict], path: Path, columns: list[str] = COLUMNS) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
