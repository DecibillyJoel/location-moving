"""Rent command: fetch Zillow asking rents for top ranked places."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from tool import config, keys, store
from tool import states as state_meta
from tool.commands.common import _rent_candidates, select_stale
from tool.sources import zillow


def cmd_rent(args) -> int:
    cfg = config.load_config(args.config)
    state_codes = state_meta.parse_states(args.states)
    today = date.today()
    today_text = today.isoformat()
    with store.open_db(Path(args.db)) as conn:
        candidates = _rent_candidates(
            conn,
            state_codes,
            args.wage,
            args.hours,
            args.rent_share,
            args.min_pop,
            args.top,
            weights=cfg.weights,
            params=cfg.params,
        )
        selected, skipped = select_stale(
            candidates, "zillow_fetched_at", args.max_age, args.refresh, today
        )
        groups: dict[str, list[dict]] = {}
        for place in selected:
            search = zillow.search_name(place["name"], place["state"])
            groups.setdefault(search, []).append(place)
        max_results = len(groups) * zillow.MAX_ITEMS
        estimated_cost = max_results * zillow.COST_PER_RESULT
        total = len(selected)
        plan = (
            f"plan: {total} places, skipped {skipped}, max {max_results} results, "
            f"estimate ${estimated_cost:.4f}"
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
        max_cost = getattr(args, "max_cost", None)
        if max_cost is not None and estimated_cost > max_cost:
            raise RuntimeError(
                f"estimated cost ${estimated_cost:.4f} exceeds --max-cost ${max_cost:.4f}"
            )
        key = keys.require_key("APIFY_API_KEY")

        def fetch_group(places):
            first = places[0]
            return zillow.fetch_place_rentals(first["name"], first["state"], key)

        results = 0
        ok = failed = 0
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {
                pool.submit(fetch_group, places): places for places in groups.values()
            }
            for future in as_completed(futures):
                places = futures[future]
                try:
                    items = future.result()
                except Exception as exc:
                    for place in places:
                        print(f"warning: zillow skipped for {place['name']}: {exc}")
                    failed += len(places)
                    continue
                results += len(items)
                for place in places:
                    row = zillow.row_for(place["geoid"], items, today_text)
                    with store.transaction(conn):
                        store.upsert(conn, "zillow_rent", [row], ("geoid",), commit=False)
                        store.log_fetch(
                            conn, "zillow", place["state"], today_text, commit=False
                        )
                    ok += 1
        print(
            f"zillow: fetched {ok}, failed {failed}, skipped {skipped}, results {results}, "
            f"cost ${results * zillow.COST_PER_RESULT:.4f}"
        )
    return 0
