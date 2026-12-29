"""Fetch command: Census, walkability, crime, BEA, and extra sources."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from tool import keys, store
from tool import states as state_meta
from tool.commands.common import _crime_row
from tool.sources import bea, cbsa, census, county, crime, hud, walkability


def _lookup_county(lat: float, lon: float):
    try:
        return county.lookup_point(lat, lon), None
    except Exception as exc:
        return None, exc


def cmd_fetch(args, extra_sources=None) -> int:
    if extra_sources is None:
        extra_sources = _fetch_extra_sources
    state_codes = state_meta.parse_states(args.states)
    with store.open_db(Path(args.db)) as conn:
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

        for state in state_codes:
            fips = state_meta.STATE_FIPS[state]
            fetched = census.fetch_places(fips, census_key)
            place_rows = []
            for place in fetched:
                lat, lon, land_area = gazetteer.get(place["geoid"], (None, None, None))
                place_rows.append(
                    {
                        **place,
                        "state": state,
                        "lat": lat,
                        "lon": lon,
                        "land_area_sqmi": land_area,
                        "acs_year": census.ACS_YEAR,
                    }
                )
            if place_rows:
                with store.transaction(conn):
                    store.upsert(conn, "places", place_rows, ("geoid",), commit=False)
                    store.log_fetch(conn, "census", state, today, commit=False)
            print(f"census {state}: {len(place_rows)} places")

            active = [
                p
                for p in place_rows
                if (p["population"] or 0) >= args.min_pop and p["lat"] is not None
            ]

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

            with ThreadPoolExecutor(max_workers=8) as pool:
                points = list(pool.map(lambda p: _lookup_county(p["lat"], p["lon"]), active))
            geocoder_failed = sum(1 for _, error in points if error is not None)
            if geocoder_failed:
                print(
                    f"warning: census geocoder failed for {geocoder_failed} places in {state}"
                )

            walk_rows = []
            matched = []
            for place, (point, _) in zip(active, points):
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
                        place["name"],
                        place["lat"],
                        place["lon"],
                        agencies,
                        county_name=point.get("county_name"),
                    )
                    if agency is not None:
                        matched.append((place, agency))

            agency_by_ori = {agency["ori"]: agency["agency_name"] for _, agency in matched}
            existing_by_geoid = {
                row["geoid"]: dict(row)
                for row in conn.execute(
                    "SELECT c.* FROM crime c JOIN places p ON p.geoid = c.geoid "
                    "WHERE p.state = ?",
                    (state,),
                ).fetchall()
            }
            violent_rates = {}
            property_rates = {}
            if agency_by_ori:
                try:
                    violent_rates = crime.fetch_violent_many(
                        agency_by_ori, args.crime_year, fbi_key
                    )
                except Exception as exc:
                    print(f"warning: FBI violent crime skipped for {state}: {exc}")
                try:
                    property_rates = crime.fetch_property_many(
                        agency_by_ori, args.crime_year, fbi_key
                    )
                except Exception as exc:
                    print(f"warning: FBI property crime skipped for {state}: {exc}")
                if len(violent_rates) < len(agency_by_ori):
                    print(
                        f"warning: {len(agency_by_ori) - len(violent_rates)} agencies failed "
                        f"to fetch for {state}"
                    )
                if len(property_rates) < len(agency_by_ori):
                    print(
                        f"warning: {len(agency_by_ori) - len(property_rates)} property agencies "
                        f"failed to fetch for {state}"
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

            if walk_rows:
                with store.transaction(conn):
                    store.upsert(conn, "walkability", walk_rows, ("geoid",), commit=False)
                    store.log_fetch(conn, "walkability", state, today, commit=False)
            print(
                f"walkability {state}: {len(walk_rows)} rows from {len(walk_index)} block groups"
            )
            if crime_rows:
                with store.transaction(conn):
                    store.upsert(conn, "crime", crime_rows, ("geoid",), commit=False)
                    store.log_fetch(conn, "crime", state, today, commit=False)
            print(
                f"crime {state}: {len(crime_rows)} rows, violent {len(violent_rates)} agencies, "
                f"property {len(property_rates)} agencies"
            )

        if bea_key is not None:
            try:
                rpp = bea.fetch_state_rpp(bea_key)
            except Exception as exc:
                print(f"warning: BEA skipped: {exc}")
            else:
                if rpp:
                    with store.transaction(conn):
                        store.upsert(conn, "bea_rpp", rpp, ("state",), commit=False)
                        store.log_fetch(conn, "bea", "states", today, commit=False)
                print(f"bea: {len(rpp)} states")
        extra_sources(conn, state_codes, bea_key, Path(args.cbsa), today)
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
            if rows:
                with store.transaction(conn):
                    store.upsert(conn, "fmr", rows, ("county_fips",), commit=False)
                    store.log_fetch(conn, "hud", state, today, commit=False)
            print(f"hud {state}: {len(rows)} counties")
    try:
        rows = cbsa.fetch_counties(cbsa_path)
    except Exception as exc:
        print(f"warning: CBSA crosswalk skipped: {exc}")
    else:
        if rows:
            with store.transaction(conn):
                store.upsert(conn, "county_cbsa", rows, ("county_fips",), commit=False)
                store.log_fetch(conn, "cbsa", "us", today, commit=False)
        print(f"cbsa: {len(rows)} counties")
    if bea_key is not None:
        try:
            parts = [state_meta.STATE_FIPS[state] for state in states]
            rows = bea.fetch_rpp_parts(bea_key, parts)
        except Exception as exc:
            print(f"warning: BEA RPP parts skipped: {exc}")
        else:
            if rows:
                with store.transaction(conn):
                    store.upsert(conn, "rpp_parts", rows, ("level", "geo_fips"), commit=False)
                    store.log_fetch(conn, "rpp_parts", "us", today, commit=False)
            print(f"rpp_parts: {len(rows)} rows")
