"""Show command: print one place with sources and quality fields."""
from __future__ import annotations

from pathlib import Path

from tool import store
from tool.commands.common import (
    _crime_flag,
    _crime_value,
    _property_crime_flag,
    _property_crime_value,
)
from tool.states import STATE_NAMES


def _raw(value) -> str:
    return "n/a" if value is None else str(value)


def cmd_show(args) -> int:
    needle = args.name.lower()
    with store.open_db(Path(args.db), read_only=True) as conn:
        matches = [
            dict(r)
            for r in store.places(conn, None)
            if needle in (r["name"] or "").lower()
        ]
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
                f"  Zillow 1BR: rent={_raw(row['zillow_rent_1br'])} "
                f"low={_raw(row['zillow_low_1br'])} high={_raw(row['zillow_high_1br'])} "
                f"listings={_raw(row['zillow_listings_1br'])} "
                f"fetched={_raw(row['zillow_fetched_at'])}"
            )
            print(f"  Zillow URL: {_raw(row['zillow_url'])}")
            print(
                f"  BEA price level: {_raw(row['cost_index'])} ({_raw(row['cost_level'])})"
            )
            print(
                f"  internet: wired={_raw(row['wired_share'])} fast={_raw(row['fast_share'])} "
                f"latency={_raw(row['latency_ms'])} ms tests={_raw(row['tests'])} "
                f"down={_raw(row['download_kbps'])} kbps up={_raw(row['upload_kbps'])} kbps"
            )
            print(f"  median household income: {row['median_income']}")
            print(
                f"  walkability index: {row['nat_walk_ind']} "
                f"(block group {row['block_group']})"
            )
            print(
                f"  amenities: coffee={_raw(row['coffee'])} food={_raw(row['food_drink'])} "
                f"shops={_raw(row['shops'])} fitness={_raw(row['fitness'])} "
                f"parks={_raw(row['parks'])} entertainment={_raw(row['entertainment'])} "
                f"nightlife={_raw(row['nightlife'])} social={_raw(row['social'])} "
                f"music={_raw(row['music'])} gaming={_raw(row['gaming'])} "
                f"tech={_raw(row['tech'])} nerd={_raw(row['nerd'])} "
                f"essentials={_raw(row['essentials'])}"
            )
            print(
                f"  walks: grocery={_raw(row['grocery_walk_m'])} m "
                f"pharmacy={_raw(row['pharmacy_walk_m'])} m "
                f"transit={_raw(row['transit_walk_m'])} m  "
                f"transit_freq={_raw(row['transit_freq'])}"
            )
            print(f"  EPA transit: stop distance={_raw(row['transit_dist_m'])} m")
            print(
                f"  FBI violent crime rate: {row['violent_rate']} per 100,000  "
                f"scope={row['crime_scope']}  agency={row['agency_name']}  "
                f"year={row['crime_year']}"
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
                f"  crime web: rate={_raw(row['crime_web_rate'])} "
                f"scope={_raw(row['crime_web_scope'])} "
                f"source={_raw(row['crime_web_source'])} "
                f"fetched={_raw(row['crime_web_fetched_at'])}"
            )
            print(f"  crime web URL: {_raw(row['crime_web_url'])}")
            print(
                f"  FBI property crime rate: {row['property_rate']} per 100,000  "
                f"scope={row['crime_scope']}  agency={row['agency_name']}  "
                f"year={row['crime_year']}"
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
