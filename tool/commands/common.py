"""Shared scoring, state parsing, crime-row, and cache freshness helpers for CLI commands."""
from __future__ import annotations

from datetime import date

from tool import score, store
from tool.states import STATE_NAMES, StateError, parse_states

STATE_CODES = tuple(STATE_NAMES)


def _states(text: str) -> list[str]:
    return parse_states(text)


def _rent_value(record: dict) -> tuple[float | None, str | None]:
    if record.get("zillow_rent_1br") is not None:
        return record["zillow_rent_1br"], "zillow"
    if record.get("fmr_1br") is not None:
        return record["fmr_1br"], "fmr"
    return None, None


def _crime_value(record: dict) -> tuple[float | None, str | None]:
    if record.get("crime_web_rate") is not None:
        return record["crime_web_rate"], "web"
    if record.get("violent_rate") is not None:
        return record["violent_rate"], "fbi"
    return None, None


def _property_crime_value(record: dict) -> tuple[float | None, str | None]:
    if record.get("property_web_rate") is not None:
        return record["property_web_rate"], "web"
    if record.get("property_rate") is not None:
        return record["property_rate"], "fbi"
    return None, None


def _crime_flag(record: dict) -> str | None:
    flags = []
    months = record.get("crime_months_reported")
    if months is not None and months < 12:
        flags.append("partial_months")
    participated = record.get("crime_participated_population")
    agency = record.get("crime_agency_population")
    if participated is not None and agency is not None and participated < agency:
        flags.append("partial_population")
    web_rate = record.get("crime_web_rate")
    fbi_rate = record.get("violent_rate")
    if web_rate is not None and fbi_rate is not None:
        if fbi_rate <= 0:
            if web_rate > 0:
                flags.append("disagree")
        else:
            ratio = web_rate / fbi_rate
            if ratio >= 2 or ratio <= 0.5:
                flags.append("disagree")
    if flags:
        return "+".join(flags)
    return "ok" if _crime_value(record)[0] is not None else None


def _property_crime_flag(record: dict) -> str | None:
    flags = []
    months = record.get("property_months_reported")
    if months is not None and months < 12:
        flags.append("partial_months")
    participated = record.get("property_participated_population")
    agency = record.get("crime_agency_population")
    if participated is not None and agency is not None and participated < agency:
        flags.append("partial_population")
    web_rate = record.get("property_web_rate")
    fbi_rate = record.get("property_rate")
    if web_rate is not None and fbi_rate is not None:
        if fbi_rate <= 0:
            if web_rate > 0:
                flags.append("disagree")
        else:
            ratio = web_rate / fbi_rate
            if ratio >= 2 or ratio <= 0.5:
                flags.append("disagree")
    if flags:
        return "+".join(flags)
    return "ok" if _property_crime_value(record)[0] is not None else None


def _sub_scores(
    record: dict,
    rent_cap: float,
    weights: dict[str, float] | None = None,
    zero_rent: float | None = None,
    params: score.ScoreParams | None = None,
) -> dict:
    p = params or score.ScoreParams()
    walk = record.get("nat_walk_ind")
    rent = _rent_value(record)[0]
    rate = _crime_value(record)[0]
    prop_rate = _property_crime_value(record)[0]
    cost_index = record.get("cost_index")
    cost_score = score.cost_of_living_score(cost_index) if cost_index is not None else None
    has_access = record.get("coffee") is not None
    amenities = score.amenity_score(record, p) if has_access else None
    commutability = (
        score.commutability_score(
            record.get("grocery_walk_m"),
            record.get("pharmacy_walk_m"),
            record.get("transit_walk_m"),
            record.get("essentials"),
            record.get("transit_freq"),
        )
        if has_access
        else None
    )
    internet = score.internet_score(
        record.get("wired_share"),
        record.get("fast_share"),
        record.get("latency_ms"),
        record.get("tests"),
    )
    sub = {
        "walkability": score.walkability_score(walk) if walk is not None else None,
        "amenities": amenities,
        "commutability": commutability,
        "cost_of_living": cost_score,
        "internet": internet,
        "demographics": score.demographics_score(
            record.get("median_age"),
            score.population_density(record.get("population"), record.get("land_area_sqmi")),
            p,
        ),
        "crime": score.crime_score(rate, p) if rate is not None else None,
        "property_crime": (
            score.property_crime_score(prop_rate, p) if prop_rate is not None else None
        ),
        "rent": score.rent_score(rent, rent_cap, zero_rent, p) if rent is not None else None,
    }
    sub["well_roundedness"] = score.well_roundedness_score(sub, weights)
    return sub


def _rent_candidates(
    conn,
    states: list[str],
    wage: float,
    hours: float,
    rent_share: float,
    min_pop: int,
    top: int,
    weights: dict[str, float] | None = None,
    params: score.ScoreParams | None = None,
) -> list[dict]:
    weights = weights or score.DEFAULT_WEIGHTS
    p = params or score.ScoreParams()
    rent_cap = score.rent_cap_for(wage, hours, rent_share)
    zero_rent = score.rent_cap_for(wage, hours, p.rent_zero_share)
    ranked = []
    for place in store.places(conn, states):
        record = dict(place)
        if (record.get("population") or 0) < min_pop:
            continue
        sub = _sub_scores(record, rent_cap, weights, zero_rent, p)
        ranked.append((round(score.available_total(sub, weights), 2), record))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [record for _, record in ranked[:top]]


def build_rank_rows(
    places: list[dict],
    wage: float,
    hours: float,
    rent_share: float,
    weights: dict[str, float] | None = None,
    params: score.ScoreParams | None = None,
) -> list[dict]:
    weights = weights or score.DEFAULT_WEIGHTS
    p = params or score.ScoreParams()
    rent_cap = score.rent_cap_for(wage, hours, rent_share)
    zero_rent = score.rent_cap_for(wage, hours, p.rent_zero_share)
    rows = []
    for place in places:
        record = dict(place)
        sub = _sub_scores(record, rent_cap, weights, zero_rent, p)
        if all(value is None for key, value in sub.items() if key != "well_roundedness"):
            continue
        walk = record.get("nat_walk_ind")
        rent_source = _rent_value(record)[1]
        cost_index = record.get("cost_index")
        density = score.population_density(
            record.get("population"), record.get("land_area_sqmi")
        )
        _, crime_source = _crime_value(record)
        _, property_source = _property_crime_value(record)
        row = {
            "name": record.get("name"),
            "state": record.get("state"),
            "population": record.get("population"),
            "land_area_sqmi": record.get("land_area_sqmi"),
            "population_density": (
                round(density, 1) if density is not None else None
            ),
            "median_rent": record.get("median_rent"),
            "median_income": record.get("median_income"),
            "median_age": record.get("median_age"),
            "fmr_1br": record.get("fmr_1br"),
            "fmr_2br": record.get("fmr_2br"),
            "rent_source": rent_source,
            "zillow_rent_1br": record.get("zillow_rent_1br"),
            "zillow_low_1br": record.get("zillow_low_1br"),
            "zillow_listings_1br": record.get("zillow_listings_1br"),
            "nat_walk_ind": walk,
            "violent_rate": record.get("violent_rate"),
            "crime_scope": record.get("crime_scope"),
            "cost_index": cost_index,
            "cost_level": record.get("cost_level"),
            "wired_share": record.get("wired_share"),
            "fast_share": record.get("fast_share"),
            "latency_ms": record.get("latency_ms"),
            "download_kbps": record.get("download_kbps"),
            "upload_kbps": record.get("upload_kbps"),
            "tests": record.get("tests"),
            "coffee": record.get("coffee"),
            "food_drink": record.get("food_drink"),
            "shops": record.get("shops"),
            "fitness": record.get("fitness"),
            "parks": record.get("parks"),
            "entertainment": record.get("entertainment"),
            "nightlife": record.get("nightlife"),
            "social": record.get("social"),
            "music": record.get("music"),
            "gaming": record.get("gaming"),
            "tech": record.get("tech"),
            "nerd": record.get("nerd"),
            "essentials": record.get("essentials"),
            "grocery_walk_m": record.get("grocery_walk_m"),
            "pharmacy_walk_m": record.get("pharmacy_walk_m"),
            "transit_walk_m": record.get("transit_walk_m"),
            "transit_freq": record.get("transit_freq"),
            "walkability_score": (
                round(sub["walkability"], 1) if sub["walkability"] is not None else None
            ),
            "amenities_score": (
                round(sub["amenities"], 1) if sub["amenities"] is not None else None
            ),
            "commutability_score": (
                round(sub["commutability"], 1) if sub["commutability"] is not None else None
            ),
            "cost_of_living_score": (
                round(sub["cost_of_living"], 1) if sub["cost_of_living"] is not None else None
            ),
            "internet_score": (
                round(sub["internet"], 1) if sub["internet"] is not None else None
            ),
            "demographics_score": (
                round(sub["demographics"], 1) if sub["demographics"] is not None else None
            ),
            "crime_score": round(sub["crime"], 1) if sub["crime"] is not None else None,
            "crime_source": crime_source,
            "crime_months_reported": record.get("crime_months_reported"),
            "crime_web_rate": record.get("crime_web_rate"),
            "crime_web_url": record.get("crime_web_url"),
            "crime_flag": _crime_flag(record),
            "property_crime_score": (
                round(sub["property_crime"], 1)
                if sub["property_crime"] is not None
                else None
            ),
            "property_rate": record.get("property_rate"),
            "property_crime_source": property_source,
            "property_crime_months_reported": record.get("property_months_reported"),
            "property_crime_web_rate": record.get("property_web_rate"),
            "property_crime_web_url": record.get("property_web_url"),
            "property_crime_flag": _property_crime_flag(record),
            "rent_score": round(sub["rent"], 1) if sub["rent"] is not None else None,
            "well_roundedness_score": (
                round(sub["well_roundedness"], 1)
                if sub["well_roundedness"] is not None
                else None
            ),
            "total_score": round(score.available_total(sub, weights), 2),
            "partial": any(
                value is None and weights.get(key, 0) > 0 for key, value in sub.items()
            ),
            "acs_year": record.get("acs_year"),
            "crime_year": record.get("crime_year"),
        }
        rows.append(row)
    rows.sort(key=lambda row: row["total_score"], reverse=True)
    return rows


CRIME_ROW_KEYS = (
    "geoid",
    "ori",
    "agency_name",
    "agency_type",
    "crime_scope",
    "violent_crimes",
    "agency_population",
    "violent_rate",
    "year",
    "months_reported",
    "participated_population",
    "property_crimes",
    "property_rate",
    "property_months_reported",
    "property_participated_population",
)


def _crime_row(
    existing: dict | None,
    place: dict,
    agency: dict,
    year: int,
    violent: dict | None,
    property_: dict | None,
) -> dict:
    row = dict(existing) if existing is not None else {}
    row.update(
        {
            "geoid": place.get("geoid"),
            "ori": agency.get("ori"),
            "agency_name": agency.get("agency_name"),
            "agency_type": agency.get("agency_type"),
            "crime_scope": agency.get("crime_scope"),
            "year": str(year),
        }
    )
    if violent is not None:
        row.update(
            {
                "violent_crimes": violent.get("violent_crimes"),
                "agency_population": violent.get("agency_population"),
                "violent_rate": violent.get("violent_rate"),
                "months_reported": violent.get("months_reported"),
                "participated_population": violent.get("participated_population"),
            }
        )
    if property_ is not None:
        row.update(
            {
                "property_crimes": property_.get("violent_crimes"),
                "property_rate": property_.get("violent_rate"),
                "property_months_reported": property_.get("months_reported"),
                "property_participated_population": property_.get("participated_population"),
            }
        )
        if violent is None:
            population = property_.get("agency_population")
            if population is not None:
                row["agency_population"] = population
    return {key: row.get(key) for key in CRIME_ROW_KEYS}


def select_stale(
    candidates: list[dict],
    fetched_key: str,
    max_age: int,
    refresh: bool,
    today: date,
) -> tuple[list[dict], int]:
    """Split candidates into stale selected places and skipped recent count."""
    selected = []
    skipped = 0
    for place in candidates:
        fetched = place.get(fetched_key)
        if not refresh and fetched:
            try:
                age = (today - date.fromisoformat(fetched)).days
            except (TypeError, ValueError):
                age = None
            if age is not None and age < max_age:
                skipped += 1
                continue
        selected.append(place)
    return selected, skipped
