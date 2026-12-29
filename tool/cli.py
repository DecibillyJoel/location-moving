"""Command line interface: fetch, rank, show."""
from __future__ import annotations

import argparse
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from tool import config, keys, report, score, store
from tool.sources import (
    bea,
    cbsa,
    census,
    county,
    crime,
    crime_web,
    fcc,
    hud,
    ookla,
    osm,
    walkability,
    zillow,
)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "places.sqlite"
DEFAULT_GAZETTEER = ROOT / "data" / "gazetteer.csv"
DEFAULT_OSM_DIR = ROOT / "data" / "osm"
DEFAULT_CBSA = ROOT / "data" / "list1_2023.xlsx"
DEFAULT_OOKLA_DIR = ROOT / "data" / "ookla"
DEFAULT_OOKLA_DATE = "2026-07-01"

STATE_NAMES = {
    "CT": "Connecticut",
    "DE": "Delaware",
    "GA": "Georgia",
    "MD": "Maryland",
    "NJ": "New Jersey",
    "NC": "North Carolina",
    "PA": "Pennsylvania",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "TN": "Tennessee",
    "VA": "Virginia",
}


def _raw(value) -> str:
    return "n/a" if value is None else str(value)


def _states(text: str) -> list[str]:
    return [part.strip().upper() for part in text.split(",") if part.strip()]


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
        walk = record.get("nat_walk_ind")
        rate = record.get("violent_rate")
        rent_source = _rent_value(record)[1]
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
        sub = _sub_scores(record, rent_cap, weights, zero_rent, p)
        if all(value is None for key, value in sub.items() if key != "well_roundedness"):
            continue
        density = score.population_density(
            record.get("population"), record.get("land_area_sqmi")
        )
        _, crime_source = _crime_value(record)
        prop_rate, property_source = _property_crime_value(record)
        rows.append(
            {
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
                "violent_rate": rate,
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
                "walkability_score": round(sub["walkability"], 1) if sub["walkability"] is not None else None,
                "amenities_score": round(amenities, 1) if amenities is not None else None,
                "commutability_score": round(commutability, 1) if commutability is not None else None,
                "cost_of_living_score": round(cost_score, 1) if cost_score is not None else None,
                "internet_score": round(internet, 1) if internet is not None else None,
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
                    round(sub["property_crime"], 1) if sub["property_crime"] is not None else None
                ),
                "property_rate": prop_rate,
                "property_crime_source": property_source,
                "property_crime_months_reported": record.get("property_months_reported"),
                "property_crime_web_rate": record.get("property_web_rate"),
                "property_crime_web_url": record.get("property_web_url"),
                "property_crime_flag": _property_crime_flag(record),
                "rent_score": round(sub["rent"], 1) if sub["rent"] is not None else None,
                "well_roundedness_score": (
                    round(sub["well_roundedness"], 1) if sub["well_roundedness"] is not None else None
                ),
                "total_score": round(score.available_total(sub, weights), 2),
                "partial": any(
                    value is None and weights.get(key, 0) > 0 for key, value in sub.items()
                ),
                "acs_year": record.get("acs_year"),
                "crime_year": record.get("crime_year"),
            }
        )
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
            row["agency_population"] = property_.get("agency_population")
    return {key: row.get(key) for key in CRIME_ROW_KEYS}


def cmd_fetch(args) -> int:
    conn = store.connect(Path(args.db))
    census_key = keys.require_key("CENSUS_API_KEY")
    try:
        fbi_key = keys.require_key("FBI_API_KEY")
    except keys.MissingKeyError as exc:
        print(f"warning: FBI crime skipped: {exc}")
        fbi_key = None
    try:
        bea_key = keys.require_key("BEA_API_KEY")
    except keys.MissingKeyError as exc:
        print(f"warning: BEA skipped: {exc}")
        bea_key = None
    gazetteer = census.load_gazetteer(Path(args.gazetteer))
    today = date.today().isoformat()

    for state in _states(args.states):
        fips = census.STATE_FIPS[state]
        fetched = census.fetch_places(fips, census_key)
        place_rows = []
        for place in fetched:
            lat, lon, land_area = gazetteer.get(place["geoid"], (None, None, None))
            place_rows.append(
                {**place, "state": state, "lat": lat, "lon": lon,
                 "land_area_sqmi": land_area, "acs_year": census.ACS_YEAR}
            )
        store.upsert(conn, "places", place_rows, ("geoid",))
        store.log_fetch(conn, "census", state, today)
        print(f"census {state}: {len(place_rows)} places")

        active = [p for p in place_rows if (p["population"] or 0) >= args.min_pop and p["lat"] is not None]

        agencies = []
        if fbi_key is not None:
            try:
                agencies = crime.fetch_agencies(state, fbi_key)
            except Exception as exc:
                print(f"warning: FBI crime skipped for {state}: {exc}")

        try:
            blocks = walkability.fetch_state_block_groups(fips)
        except Exception as exc:
            print(f"warning: EPA walkability skipped for {state}: {exc}")
            blocks = []
        walk_index = {row["geoid"]: row for row in blocks}

        def lookup(place):
            try:
                return county.lookup_point(place["lat"], place["lon"])
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            points = list(pool.map(lookup, active))

        walk_rows = []
        matched = []
        for place, point in zip(active, points):
            point = point or {}
            block_group = point.get("block_group")
            if block_group in walk_index:
                entry = walk_index[block_group]
                walk_rows.append(
                    {
                        "geoid": place["geoid"],
                        "nat_walk_ind": entry["nat_walk_ind"],
                        "block_group": block_group,
                        "transit_dist_m": entry["transit_dist_m"],
                        "transit_freq": entry["transit_freq"],
                    }
                )
            if fbi_key is not None:
                agency = crime.match_agency(
                    place["name"], place["lat"], place["lon"], agencies, county_name=point.get("county_name")
                )
                if agency is not None:
                    matched.append((place, agency))

        agency_by_ori = {agency["ori"]: agency["agency_name"] for _, agency in matched}
        existing_by_geoid = {
            row["geoid"]: dict(row)
            for row in conn.execute(
                "SELECT c.* FROM crime c JOIN places p ON p.geoid = c.geoid WHERE p.state = ?",
                (state,),
            ).fetchall()
        }
        violent_rates = {}
        property_rates = {}
        if agency_by_ori:
            violent_rates = crime.fetch_violent_many(agency_by_ori, args.crime_year, fbi_key)
            property_rates = crime.fetch_property_many(agency_by_ori, args.crime_year, fbi_key)
            if len(violent_rates) < len(agency_by_ori):
                print(
                    f"warning: {len(agency_by_ori) - len(violent_rates)} agencies failed to fetch for {state}"
                )
            if len(property_rates) < len(agency_by_ori):
                print(
                    f"warning: {len(agency_by_ori) - len(property_rates)} property agencies failed to fetch for {state}"
                )

        crime_rows = []
        for place, agency in matched:
            existing = existing_by_geoid.get(place["geoid"])
            violent = violent_rates.get(agency["ori"])
            prop = property_rates.get(agency["ori"])
            if violent is None and prop is None:
                continue
            crime_rows.append(
                _crime_row(existing, place, agency, args.crime_year, violent, prop)
            )
        store.upsert(conn, "walkability", walk_rows, ("geoid",))
        store.log_fetch(conn, "walkability", state, today)
        print(
            f"walkability {state}: {len(walk_rows)} rows from {len(walk_index)} block groups"
        )
        store.upsert(conn, "crime", crime_rows, ("geoid",))
        store.log_fetch(conn, "crime", state, today)
        print(
            f"crime {state}: {len(crime_rows)} rows, violent {len(violent_rates)} agencies, "
            f"property {len(property_rates)} agencies"
        )

    if bea_key is not None:
        try:
            rpp = bea.fetch_state_rpp(bea_key)
        except RuntimeError as exc:
            print(f"warning: BEA skipped: {exc}")
        else:
            store.upsert(conn, "bea_rpp", rpp, ("state",))
            store.log_fetch(conn, "bea", "states", today)
            print(f"bea: {len(rpp)} states")
    _fetch_extra_sources(conn, _states(args.states), bea_key, Path(args.cbsa), today)
    return 0


def _fetch_extra_sources(conn, states, bea_key, cbsa_path, today):
    try:
        hud_key = keys.require_key("HUDUSER_API_KEY")
    except keys.MissingKeyError as exc:
        print(f"warning: HUD FMR skipped: {exc}")
    else:
        for state in states:
            try:
                rows = hud.fetch_state_fmr(state, hud_key)
            except Exception as exc:
                print(f"warning: HUD FMR skipped for {state}: {exc}")
                continue
            store.upsert(conn, "fmr", rows, ("county_fips",))
            store.log_fetch(conn, "hud", state, today)
            print(f"hud {state}: {len(rows)} counties")
    try:
        rows = cbsa.fetch_counties(cbsa_path)
    except Exception as exc:
        print(f"warning: CBSA crosswalk skipped: {exc}")
    else:
        store.upsert(conn, "county_cbsa", rows, ("county_fips",))
        store.log_fetch(conn, "cbsa", "us", today)
        print(f"cbsa: {len(rows)} counties")
    if bea_key is not None:
        try:
            rows = bea.fetch_rpp_parts(bea_key, list(census.STATE_FIPS.values()))
        except Exception as exc:
            print(f"warning: BEA RPP parts skipped: {exc}")
        else:
            store.upsert(conn, "rpp_parts", rows, ("level", "geo_fips"))
            store.log_fetch(conn, "rpp_parts", "us", today)
            print(f"rpp_parts: {len(rows)} rows")


def _clear_internet_columns(conn, state, columns):
    assignments = ", ".join(f"{column} = NULL" for column in columns)
    conn.execute(
        f"UPDATE internet SET {assignments} "
        "WHERE geoid IN (SELECT geoid FROM places WHERE state = ?)",
        (state,),
    )
    conn.commit()


def cmd_internet(args) -> int:
    conn = store.connect(Path(args.db))
    today = date.today().isoformat()
    states = _states(args.states)
    username = hash_value = None
    try:
        username = keys.require_key("FCC_API_USERNAME")
        hash_value = keys.require_key("FCC_API_HASH")
    except keys.MissingKeyError as exc:
        print(f"warning: FCC skipped: {exc}")
        username = hash_value = None
    if username and hash_value:
        as_of = None
        try:
            as_of = fcc.latest_as_of_date(username, hash_value)
            files = fcc.list_state_files(as_of, username, hash_value)
        except Exception as exc:
            print(f"warning: FCC skipped: {exc}")
            as_of = None
        if as_of is not None:
            for state in states:
                file_id = files.get(census.STATE_FIPS[state])
                if file_id is None:
                    print(f"warning: FCC skipped for {state}: no place summary file")
                    continue
                try:
                    rows = fcc.fetch_state_places(file_id, username, hash_value)
                except Exception as exc:
                    print(f"warning: FCC skipped for {state}: {exc}")
                    continue
                _clear_internet_columns(conn, state, ("wired_share", "fast_share", "fcc_as_of"))
                store.upsert(
                    conn, "internet", [{**row, "fcc_as_of": as_of} for row in rows], ("geoid",)
                )
                store.log_fetch(conn, "fcc", state, today)
                print(f"fcc {state}: {len(rows)} places")
    path = None
    try:
        path = ookla.ensure_tiles(args.ookla_date, Path(args.ookla_dir))
    except Exception as exc:
        print(f"warning: Ookla skipped: {exc}")
        path = None
    if path is not None:
        for state in states:
            places = [dict(r) for r in store.places(conn, [state])]
            try:
                rows = ookla.compute_state_rows(path, places)
            except Exception as exc:
                print(f"warning: Ookla skipped for {state}: {exc}")
                continue
            _clear_internet_columns(
                conn,
                state,
                ("latency_ms", "download_kbps", "upload_kbps", "tests", "ookla_quarter"),
            )
            store.upsert(
                conn,
                "internet",
                [{**row, "ookla_quarter": args.ookla_date} for row in rows],
                ("geoid",),
            )
            store.log_fetch(conn, "ookla", state, today)
            print(f"ookla {state}: {len(rows)} places")
    return 0


def cmd_access(args) -> int:
    conn = store.connect(Path(args.db))
    osm_dir = Path(args.osm_dir)
    today = date.today().isoformat()
    for state in _states(args.states):
        path = osm.extract_path(state, osm_dir)
        if not path.exists() or path.stat().st_size == 0:
            print(f"osm {state}: downloading {osm.BASE_URL}/{osm.SLUGS[state]}-latest.osm.pbf")
        path = osm.ensure_extract(state, osm_dir)
        places = [dict(r) for r in store.places(conn, [state])]
        rows = osm.compute_state_rows(path, places)
        conn.execute(
            "DELETE FROM amenities WHERE geoid IN (SELECT geoid FROM places WHERE state = ?)",
            (state,),
        )
        conn.commit()
        store.upsert(conn, "amenities", rows, ("geoid",))
        store.log_fetch(conn, "osm", state, today)
        print(f"osm {state}: {len(rows)} matched of {len(places)} places")
    return 0


def cmd_rent(args) -> int:
    cfg = config.load_config(args.config)
    conn = store.connect(Path(args.db))
    states = _states(args.states)
    today = date.today()
    today_text = today.isoformat()
    candidates = _rent_candidates(
        conn,
        states,
        args.wage,
        args.hours,
        args.rent_share,
        args.min_pop,
        args.top,
        weights=cfg.weights,
        params=cfg.params,
    )
    selected = []
    skipped = 0
    for place in candidates:
        fetched = place.get("zillow_fetched_at")
        if not args.refresh and fetched:
            try:
                age = (today - date.fromisoformat(fetched)).days
            except ValueError:
                age = None
            if age is not None and age < args.max_age:
                skipped += 1
                continue
        selected.append(place)
    total = len(selected)
    plan = (
        f"plan: {total} places, skipped {skipped}, max {total * zillow.MAX_ITEMS} results, "
        f"estimate ${total * zillow.MAX_ITEMS * zillow.COST_PER_RESULT:.4f}"
    )
    if args.dry_run:
        for place in selected:
            name = zillow.search_name(place["name"], place["state"])
            print(f"{place['geoid']} {place['name']} -> {name}")
        print(plan)
        return 0
    print(plan)
    if not selected:
        print(f"zillow: fetched 0, failed 0, skipped {skipped}, results 0, cost $0.0000")
        return 0
    key = keys.require_key("APIFY_API_KEY")

    def fetch(place):
        try:
            return place, zillow.fetch_place_rentals(place["name"], place["state"], key), None
        except Exception as exc:
            return place, None, exc

    rows = []
    results = 0
    ok = failed = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for place, items, exc in pool.map(fetch, selected):
            if exc is not None:
                print(f"warning: zillow skipped for {place['name']}: {exc}")
                failed += 1
                continue
            rows.append(zillow.row_for(place["geoid"], items, today_text))
            results += len(items)
            ok += 1
    store.upsert(conn, "zillow_rent", rows, ("geoid",))
    for state in states:
        if any(place["state"] == state for place in selected):
            store.log_fetch(conn, "zillow", state, today_text)
    print(
        f"zillow: fetched {ok}, failed {failed}, skipped {skipped}, results {results}, "
        f"cost ${results * zillow.COST_PER_RESULT:.4f}"
    )
    return 0


def cmd_verify_crime(args) -> int:
    cfg = config.load_config(args.config)
    settings = dict(cfg.crime_web)
    if args.provider is not None:
        settings["provider"] = args.provider
    if args.lookup_file is not None:
        settings["file"] = str(Path(args.lookup_file))
    if args.command is not None:
        settings["command"] = args.command
    if args.timeout is not None:
        settings["timeout"] = args.timeout
    if args.pi is not None:
        settings["pi_path"] = args.pi
    timeout = int(settings.get("timeout", 180))
    conn = store.connect(Path(args.db))
    states = _states(args.states)
    today = date.today()
    today_text = today.isoformat()
    candidates = _rent_candidates(
        conn,
        states,
        args.wage,
        args.hours,
        args.rent_share,
        args.min_pop,
        args.top,
        weights=cfg.weights,
        params=cfg.params,
    )
    selected = []
    skipped = 0
    for place in candidates:
        fetched = place.get("crime_web_fetched_at")
        if not args.refresh and fetched:
            try:
                age = (today - date.fromisoformat(fetched)).days
            except ValueError:
                age = None
            if age is not None and age < args.max_age:
                skipped += 1
                continue
        selected.append(place)
    total = len(selected)
    plan = f"plan: {total} places, skipped {skipped}, timeout {timeout}s, workers 4"
    if args.dry_run:
        for place in selected:
            summary = crime_web.prompt_summary(
                place["name"],
                place["state"],
                args.year,
                place.get("violent_rate"),
                place.get("property_rate"),
            )
            print(f"{place['geoid']} {place['name']} -> {summary}")
        print(plan)
        return 0
    print(plan)
    if not selected:
        print(
            f"crime web: fetched 0, failed 0, skipped {skipped}, ok 0, no_data 0"
        )
        return 0
    provider = crime_web.build_provider(settings)
    if provider.mode == "none":
        print("crime web: provider is none")
        return 0
    if provider.mode == "file" and not provider.path.exists():
        print(f"crime web: lookup file not found: {provider.path}")
        return 0
    if provider.mode == "pi" and shutil.which(provider.pi_path) is None:
        raise RuntimeError(f"pi binary not found: {provider.pi_path}")

    def fetch(place):
        try:
            result = provider.lookup(
                place["geoid"],
                place["name"],
                place["state"],
                args.year,
                place.get("violent_rate"),
                place.get("property_rate"),
            )
            return place, result, None
        except Exception as exc:
            return place, None, exc

    rows = []
    fetched = failed = ok = no_data = 0
    written_states = set()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for place, result, exc in pool.map(fetch, selected):
            if exc is not None:
                print(f"warning: crime web skipped for {place['name']}: {exc}")
                failed += 1
                continue
            rows.append(crime_web.row_for(place["geoid"], args.year, result, today_text))
            fetched += 1
            if result.get("status") == "ok":
                ok += 1
            elif result.get("status") == "no_data":
                no_data += 1
            written_states.add(place["state"])
    store.upsert(conn, "crime_web", rows, ("geoid",))
    for state in states:
        if state in written_states:
            store.log_fetch(conn, "crime_web", state, today_text)
    print(
        f"crime web: fetched {fetched}, failed {failed}, skipped {skipped}, "
        f"ok {ok}, no_data {no_data}"
    )
    return 0


def cmd_refresh_crime(args) -> int:
    conn = store.connect(Path(args.db))
    states = _states(args.states)
    today = date.today().isoformat()
    key = keys.require_key("FBI_API_KEY")
    marks = ", ".join("?" for _ in states)
    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT c.*, p.state AS place_state FROM crime c "
            "JOIN places p ON p.geoid = c.geoid "
            f"WHERE p.state IN ({marks})",
            states,
        ).fetchall()
    ]
    agency_names = {row["ori"]: row["agency_name"] for row in rows if row["ori"]}
    violent_rates = crime.fetch_violent_many(agency_names, args.year, key)
    property_rates = crime.fetch_property_many(agency_names, args.year, key)
    updated_rows = []
    violent_updated = violent_failed = property_updated = property_failed = 0
    written_states = set()
    for row in rows:
        ori = row["ori"]
        violent = violent_rates.get(ori)
        prop = property_rates.get(ori)
        if violent is None:
            violent_failed += 1
        else:
            violent_updated += 1
        if prop is None:
            property_failed += 1
        else:
            property_updated += 1
        if violent is None and prop is None:
            continue
        place = {"geoid": row["geoid"]}
        agency = {
            "ori": row["ori"],
            "agency_name": row["agency_name"],
            "agency_type": row["agency_type"],
            "crime_scope": row["crime_scope"],
        }
        updated_rows.append(_crime_row(row, place, agency, args.year, violent, prop))
        written_states.add(row["place_state"])
    store.upsert(conn, "crime", updated_rows, ("geoid",))
    for state in states:
        if state in written_states:
            store.log_fetch(conn, "fbi", state, today)
    print(
        f"fbi: violent updated {violent_updated}, failed {violent_failed}, "
        f"property updated {property_updated}, failed {property_failed}"
    )
    return 0


def cmd_rank(args) -> int:
    cfg = config.load_config(args.config)
    conn = store.connect(Path(args.db))
    states = _states(args.states)
    places = [dict(r) for r in store.places(conn, states) if (r["population"] or 0) >= args.min_pop]
    ranked = build_rank_rows(
        places, args.wage, args.hours, args.rent_share, weights=cfg.weights, params=cfg.params
    )
    rent_cap = score.rent_cap_for(args.wage, args.hours, args.rent_share)
    excluded = 0
    if args.exclude_zero_rent:
        kept = [row for row in ranked if row["rent_score"] != 0]
        excluded = len(ranked) - len(kept)
        ranked = kept
    partial = sum(1 for row in ranked if row["partial"])
    filter_note = f", excluded zero rent: {excluded}" if args.exclude_zero_rent else ""
    print(
        f"rent cap: ${rent_cap:,.0f}/mo at ${args.wage:g}/hr x {args.hours:g}h. "
        f"places: {len(places)}, scored: {len(ranked)}, partial: {partial}{filter_note}"
    )
    print(report.format_table(ranked, report.COLUMNS))
    if args.out:
        report.write_csv(ranked, Path(args.out), report.COLUMNS)
        print(f"wrote {args.out}")
    return 0


def cmd_show(args) -> int:
    conn = store.connect(Path(args.db))
    needle = args.name.lower()
    matches = [dict(r) for r in store.places(conn, None) if needle in (r["name"] or "").lower()]
    if not matches:
        print(f"no place matches {args.name!r}")
        return 1
    for row in matches:
        print(row["name"])
        print(f"  population: {row['population']}  (ACS {row['acs_year']})")
        print(f"  median gross rent: {row['median_rent']}")
        county_fips = row["block_group"][:5] if row.get("block_group") else None
        print(
            f"  HUD FMR: 1BR={_raw(row['fmr_1br'])} 2BR={_raw(row['fmr_2br'])} "
            f"(county {_raw(county_fips)}, year {_raw(row['fmr_year'])})"
        )
        print(
            f"  Zillow 1BR: rent={_raw(row['zillow_rent_1br'])} low={_raw(row['zillow_low_1br'])} "
            f"high={_raw(row['zillow_high_1br'])} listings={_raw(row['zillow_listings_1br'])} "
            f"fetched={_raw(row['zillow_fetched_at'])}"
        )
        print(f"  Zillow URL: {_raw(row['zillow_url'])}")
        print(f"  BEA price level: {_raw(row['cost_index'])} ({_raw(row['cost_level'])})")
        print(
            f"  internet: wired={_raw(row['wired_share'])} fast={_raw(row['fast_share'])} "
            f"latency={_raw(row['latency_ms'])} ms tests={_raw(row['tests'])} "
            f"down={_raw(row['download_kbps'])} kbps up={_raw(row['upload_kbps'])} kbps"
        )
        print(f"  median household income: {row['median_income']}")
        print(f"  walkability index: {row['nat_walk_ind']}  (block group {row['block_group']})")
        print(
            f"  amenities: coffee={_raw(row['coffee'])} food={_raw(row['food_drink'])} "
            f"shops={_raw(row['shops'])} fitness={_raw(row['fitness'])} parks={_raw(row['parks'])} "
            f"entertainment={_raw(row['entertainment'])} nightlife={_raw(row['nightlife'])} "
            f"social={_raw(row['social'])} music={_raw(row['music'])} gaming={_raw(row['gaming'])} "
            f"tech={_raw(row['tech'])} nerd={_raw(row['nerd'])} essentials={_raw(row['essentials'])}"
        )
        print(
            f"  walks: grocery={_raw(row['grocery_walk_m'])} m pharmacy={_raw(row['pharmacy_walk_m'])} m "
            f"transit={_raw(row['transit_walk_m'])} m  transit_freq={_raw(row['transit_freq'])}"
        )
        print(f"  EPA transit: stop distance={_raw(row['transit_dist_m'])} m")
        print(
            f"  FBI violent crime rate: {row['violent_rate']} per 100,000  "
            f"scope={row['crime_scope']}  agency={row['agency_name']}  year={row['crime_year']}"
        )
        _, crime_source = _crime_value(row)
        print(f"  crime source: {_raw(crime_source)}")
        print(
            f"  crime quality: months={_raw(row['crime_months_reported'])} "
            f"participated_population={_raw(row['crime_participated_population'])} "
            f"agency_population={_raw(row['crime_agency_population'])} "
            f"flag={_raw(_crime_flag(row))}"
        )
        print(
            f"  crime web: rate={_raw(row['crime_web_rate'])} scope={_raw(row['crime_web_scope'])} "
            f"source={_raw(row['crime_web_source'])} fetched={_raw(row['crime_web_fetched_at'])}"
        )
        print(f"  crime web URL: {_raw(row['crime_web_url'])}")
        print(
            f"  FBI property crime rate: {row['property_rate']} per 100,000  "
            f"scope={row['crime_scope']}  agency={row['agency_name']}  year={row['crime_year']}"
        )
        _, property_source = _property_crime_value(row)
        print(f"  property crime source: {_raw(property_source)}")
        print(
            f"  property crime quality: months={_raw(row['property_months_reported'])} "
            f"participated_population={_raw(row['property_participated_population'])} "
            f"agency_population={_raw(row['crime_agency_population'])} "
            f"flag={_raw(_property_crime_flag(row))}"
        )
        print(
            f"  property crime web: rate={_raw(row['property_web_rate'])} "
            f"scope={_raw(row['property_web_scope'])} "
            f"source={_raw(row['property_web_source'])} "
            f"fetched={_raw(row['crime_web_fetched_at'])}"
        )
        print(f"  property crime web URL: {_raw(row['property_web_url'])}")
        name = STATE_NAMES.get(row["state"])
        rpp = store.state_rpp(conn, name) if name else None
        if rpp:
            print(f"  BEA state price parity: {rpp['rpp']}  ({rpp['year']})")
        print()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="places", description="Rank US places for relocation criteria."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="fetch data into the SQLite cache")
    p_fetch.add_argument("--states", required=True)
    p_fetch.add_argument("--db", default=str(DEFAULT_DB))
    p_fetch.add_argument("--gazetteer", default=str(DEFAULT_GAZETTEER))
    p_fetch.add_argument("--crime-year", type=int, default=2024)
    p_fetch.add_argument("--min-pop", type=int, default=2000)
    p_fetch.add_argument("--cbsa", default=str(DEFAULT_CBSA))
    p_fetch.set_defaults(func=cmd_fetch)

    p_internet = sub.add_parser("internet", help="fetch FCC and Ookla internet data")
    p_internet.add_argument("--states", required=True)
    p_internet.add_argument("--db", default=str(DEFAULT_DB))
    p_internet.add_argument("--ookla-dir", default=str(DEFAULT_OOKLA_DIR))
    p_internet.add_argument("--ookla-date", default=DEFAULT_OOKLA_DATE)
    p_internet.set_defaults(func=cmd_internet)

    p_access = sub.add_parser(
        "access", help="download OSM extracts and compute amenities and commutability"
    )
    p_access.add_argument("--states", required=True)
    p_access.add_argument("--db", default=str(DEFAULT_DB))
    p_access.add_argument("--osm-dir", default=str(DEFAULT_OSM_DIR))
    p_access.set_defaults(func=cmd_access)

    p_rank = sub.add_parser("rank", help="score and rank cached places")
    p_rank.add_argument("--states", required=True)
    p_rank.add_argument("--wage", type=float, default=20.0)
    p_rank.add_argument("--hours", type=float, default=40.0)
    p_rank.add_argument("--rent-share", type=float, default=0.30)
    p_rank.add_argument("--min-pop", type=int, default=5000)
    p_rank.add_argument("--exclude-zero-rent", action="store_true")
    p_rank.add_argument("--db", default=str(DEFAULT_DB))
    p_rank.add_argument("--config", default=None)
    p_rank.add_argument("--out", default=None)
    p_rank.set_defaults(func=cmd_rank)

    p_rent = sub.add_parser("rent", help="fetch zillow 1-bedroom asking rents for top places")
    p_rent.add_argument("--states", required=True)
    p_rent.add_argument("--top", type=int, default=100)
    p_rent.add_argument("--wage", type=float, default=20.0)
    p_rent.add_argument("--hours", type=float, default=40.0)
    p_rent.add_argument("--rent-share", type=float, default=0.30)
    p_rent.add_argument("--min-pop", type=int, default=5000)
    p_rent.add_argument("--max-age", type=int, default=7)
    p_rent.add_argument("--refresh", action="store_true")
    p_rent.add_argument("--dry-run", action="store_true")
    p_rent.add_argument("--db", default=str(DEFAULT_DB))
    p_rent.add_argument("--config", default=None)
    p_rent.set_defaults(func=cmd_rent)

    p_verify = sub.add_parser(
        "verify-crime", help="verify crime rates for top places with a lookup provider"
    )
    p_verify.add_argument("--states", required=True)
    p_verify.add_argument("--top", type=int, default=100)
    p_verify.add_argument("--wage", type=float, default=20.0)
    p_verify.add_argument("--hours", type=float, default=40.0)
    p_verify.add_argument("--rent-share", type=float, default=0.30)
    p_verify.add_argument("--min-pop", type=int, default=5000)
    p_verify.add_argument("--year", type=int, default=2024)
    p_verify.add_argument("--max-age", type=int, default=30)
    p_verify.add_argument("--timeout", type=int, default=None)
    p_verify.add_argument("--provider", choices=("file", "command", "pi", "none"), default=None)
    p_verify.add_argument("--lookup-file", default=None)
    p_verify.add_argument("--command", default=None)
    p_verify.add_argument("--pi", default=None)
    p_verify.add_argument("--refresh", action="store_true")
    p_verify.add_argument("--dry-run", action="store_true")
    p_verify.add_argument("--db", default=str(DEFAULT_DB))
    p_verify.add_argument("--config", default=None)
    p_verify.set_defaults(func=cmd_verify_crime)

    p_refresh = sub.add_parser(
        "refresh-crime", help="refetch fbi crime summaries and quality fields for cached places"
    )
    p_refresh.add_argument("--states", required=True)
    p_refresh.add_argument("--year", type=int, default=2024)
    p_refresh.add_argument("--db", default=str(DEFAULT_DB))
    p_refresh.set_defaults(func=cmd_refresh_crime)

    p_show = sub.add_parser("show", help="show one place with sources")
    p_show.add_argument("name")
    p_show.add_argument("--db", default=str(DEFAULT_DB))
    p_show.set_defaults(func=cmd_show)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (keys.MissingKeyError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
