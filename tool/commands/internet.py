"""Internet command: FCC place summaries and Ookla measured speed tiles."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from tool import keys, store
from tool import states as state_meta
from tool.sources import fcc, ookla


def _clear_internet_columns(conn, state, columns):
    assignments = ", ".join(f"{column} = NULL" for column in columns)
    conn.execute(
        f"UPDATE internet SET {assignments} "
        "WHERE geoid IN (SELECT geoid FROM places WHERE state = ?)",
        (state,),
    )


def cmd_internet(args) -> int:
    state_codes = state_meta.parse_states(args.states)
    today = date.today().isoformat()
    with store.open_db(Path(args.db)) as conn:
        username = hash_value = None
        try:
            username = keys.require_key("FCC_API_USERNAME")
            hash_value = keys.require_key("FCC_API_HASH")
        except keys.MissingKeyError as exc:
            print(f"warning: FCC skipped: {exc}")
            username = hash_value = None
        if username and hash_value:
            as_of = None
            files = {}
            try:
                as_of = fcc.latest_as_of_date(username, hash_value)
                files = fcc.list_state_files(as_of, username, hash_value)
            except Exception as exc:
                print(f"warning: FCC skipped: {exc}")
                as_of = None
            if as_of is not None:
                for state in state_codes:
                    file_id = files.get(state_meta.STATE_FIPS[state])
                    if file_id is None:
                        print(f"warning: FCC skipped for {state}: no place summary file")
                        continue
                    try:
                        rows = fcc.fetch_state_places(file_id, username, hash_value)
                    except Exception as exc:
                        print(f"warning: FCC skipped for {state}: {exc}")
                        continue
                    with store.transaction(conn):
                        _clear_internet_columns(
                            conn, state, ("wired_share", "fast_share", "fcc_as_of")
                        )
                        store.upsert(
                            conn,
                            "internet",
                            [{**row, "fcc_as_of": as_of} for row in rows],
                            ("geoid",),
                            commit=False,
                        )
                        if rows:
                            store.log_fetch(conn, "fcc", state, today, commit=False)
                    print(f"fcc {state}: {len(rows)} places")

        path = None
        try:
            path = ookla.ensure_tiles(args.ookla_date, Path(args.ookla_dir))
        except Exception as exc:
            print(f"warning: Ookla skipped: {exc}")
            path = None
        if path is not None:
            for state in state_codes:
                places = [dict(r) for r in store.places(conn, [state])]
                try:
                    rows = ookla.compute_state_rows(path, places)
                except Exception as exc:
                    print(f"warning: Ookla skipped for {state}: {exc}")
                    continue
                with store.transaction(conn):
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
                        commit=False,
                    )
                    if rows:
                        store.log_fetch(conn, "ookla", state, today, commit=False)
                print(f"ookla {state}: {len(rows)} places")
    return 0
