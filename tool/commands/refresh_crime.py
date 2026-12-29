"""Refresh-crime command: refetch FBI crime summaries for cached places."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from tool import keys, store
from tool import states as state_meta
from tool.commands.common import _crime_row
from tool.sources import crime


def cmd_refresh_crime(args) -> int:
    state_codes = state_meta.parse_states(args.states)
    today = date.today().isoformat()
    key = keys.require_key("FBI_API_KEY")
    with store.open_db(Path(args.db)) as conn:
        marks = ", ".join("?" for _ in state_codes)
        rows = [
            dict(row)
            for row in conn.execute(
                "SELECT c.*, p.state AS place_state FROM crime c "
                "JOIN places p ON p.geoid = c.geoid "
                f"WHERE p.state IN ({marks})",
                state_codes,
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
        if updated_rows:
            with store.transaction(conn):
                store.upsert(conn, "crime", updated_rows, ("geoid",), commit=False)
                for state in state_codes:
                    if state in written_states:
                        store.log_fetch(conn, "fbi", state, today, commit=False)
        print(
            f"fbi: violent updated {violent_updated}, failed {violent_failed}, "
            f"property updated {property_updated}, failed {property_failed}"
        )
    return 0
