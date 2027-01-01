"""Access command: OSM extracts, amenities, and commutability."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from tool import store
from tool import states as state_meta
from tool.sources import osm


def _size(value: float) -> str:
    return f"{value / (1024 * 1024):.1f} MB"


def _rate(value: float) -> str:
    if value >= 1024 * 1024:
        return f"{value / (1024 * 1024):.1f} MB/s"
    if value >= 1024:
        return f"{value / 1024:.0f} KB/s"
    return f"{value:.0f} B/s"


def _progress(state: str):
    def report(done: int, total: int | None, speed: float) -> None:
        if total:
            percent = min(100, int(100 * done / total))
            print(
                f"osm {state}: {_size(done)} of {_size(total)} "
                f"({percent}%) {_rate(speed)}"
            )
        else:
            print(f"osm {state}: {_size(done)} {_rate(speed)}")

    return report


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
                path = osm.ensure_extract(state, osm_dir, progress=_progress(state))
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
