"""Rank command: score cached places and print or write the ranking."""
from __future__ import annotations

from pathlib import Path

from tool import config, report, score, store
from tool import states as state_meta
from tool.commands.common import build_rank_rows


def cmd_rank(args) -> int:
    cfg = config.load_config(args.config)
    state_codes = state_meta.parse_states(args.states)
    with store.open_db(Path(args.db), read_only=True) as conn:
        places = [
            dict(r)
            for r in store.places(conn, state_codes)
            if (r["population"] or 0) >= args.min_pop
        ]
        ranked = build_rank_rows(
            places,
            args.wage,
            args.hours,
            args.rent_share,
            weights=cfg.weights,
            params=cfg.params,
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
