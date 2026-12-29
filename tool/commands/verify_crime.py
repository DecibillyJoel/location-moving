"""Verify-crime command: look up crime rates with a pluggable provider."""
from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from tool import config, store
from tool import states as state_meta
from tool.commands.common import _rent_candidates, select_stale
from tool.sources import crime_web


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
    timeout = settings.get("timeout", 180)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout < 1:
        raise RuntimeError("timeout must be an integer of one or more seconds")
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
            candidates, "crime_web_fetched_at", args.max_age, args.refresh, today
        )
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
            print(f"crime web: fetched 0, failed 0, skipped {skipped}, ok 0, no_data 0")
            return 0
        provider = crime_web.build_provider(settings)
        if provider.mode == "none":
            print("crime web: provider is none")
            return 0
        if provider.mode == "file" and not provider.path.exists():
            print(f"crime web: lookup file not found: {provider.path}")
            return 0
        if isinstance(provider, crime_web.AgentProvider) and shutil.which(provider.binary) is None:
            raise RuntimeError(f"{provider.mode} binary not found: {provider.binary}")

        def fetch(place):
            return provider.lookup(
                place["geoid"],
                place["name"],
                place["state"],
                args.year,
                place.get("violent_rate"),
                place.get("property_rate"),
            )

        fetched = failed = ok = no_data = 0
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(fetch, place): place for place in selected}
            for future in as_completed(futures):
                place = futures[future]
                try:
                    result = future.result()
                except Exception as exc:
                    print(f"warning: crime web skipped for {place['name']}: {exc}")
                    failed += 1
                    continue
                row = crime_web.row_for(place["geoid"], args.year, result, today_text)
                with store.transaction(conn):
                    store.upsert(conn, "crime_web", [row], ("geoid",), commit=False)
                    store.log_fetch(
                        conn, "crime_web", place["state"], today_text, commit=False
                    )
                fetched += 1
                if result.get("status") == "ok":
                    ok += 1
                elif result.get("status") == "no_data":
                    no_data += 1
        print(
            f"crime web: fetched {fetched}, failed {failed}, skipped {skipped}, "
            f"ok {ok}, no_data {no_data}"
        )
    return 0
