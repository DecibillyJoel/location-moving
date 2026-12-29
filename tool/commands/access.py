"""Access command: OSM extracts, amenities, and commutability."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from tool import store
from tool import states as state_meta
from tool.sources import osm


def cmd_access(args) -> int:
    state_codes = state_meta.parse_states(args.states)
    osm_dir = Path(args.osm_dir)
    today = date.today().isoformat()
    with store.open_db(Path(args.db)) as conn:
        for state in state_codes:
            path = osm.extract_path(state, osm_dir)
            if not path.exists() or path.stat().st_size == 0:
                print(
                    f"osm {state}: downloading "
                    f"{osm.BASE_URL}/{osm.SLUGS[state]}-latest.osm.pbf"
                )
            try:
                path = osm.ensure_extract(state, osm_dir)
            except Exception as exc:
                print(f"warning: OSM extract skipped for {state}: {exc}")
                continue
            places = [dict(r) for r in store.places(conn, [state])]
            try:
                rows = osm.compute_state_rows(path, places)
            except Exception as exc:
                print(f"warning: OSM extract skipped for {state}: {exc}")
                continue
            with store.transaction(conn):
                conn.execute(
                    "DELETE FROM amenities WHERE geoid IN "
                    "(SELECT geoid FROM places WHERE state = ?)",
                    (state,),
                )
                store.upsert(conn, "amenities", rows, ("geoid",), commit=False)
                store.log_fetch(conn, "osm", state, today, commit=False)
            print(f"osm {state}: {len(rows)} matched of {len(places)} places")
    return 0
