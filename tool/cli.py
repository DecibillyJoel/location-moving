"""Command line interface: fetch, rank, show."""
from __future__ import annotations

import argparse
import math
import shutil
import sys
from pathlib import Path

from tool import config, keys, net, paths, report, score, store
from tool import states as state_meta
from tool.commands.common import (
    CRIME_ROW_KEYS,
    STATE_NAMES,
    _crime_flag,
    _crime_row,
    _crime_value,
    _property_crime_flag,
    _property_crime_value,
    _rent_candidates,
    _rent_value,
    _states,
    _sub_scores,
    build_rank_rows,
)
from tool.commands.access import cmd_access
from tool.commands.fetch import _fetch_extra_sources
from tool.commands.fetch import cmd_fetch as _cmd_fetch
from tool.commands.internet import _clear_internet_columns, cmd_internet
from tool.commands.rank import cmd_rank
from tool.commands.refresh_crime import cmd_refresh_crime
from tool.commands.rent import cmd_rent
from tool.commands.show import cmd_show
from tool.commands.verify_crime import cmd_verify_crime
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
from tool.states import StateError, parse_states

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = paths.default_db()
DEFAULT_GAZETTEER = paths.default_gazetteer()
DEFAULT_OSM_DIR = paths.default_osm_dir()
DEFAULT_CBSA = paths.default_cbsa()
DEFAULT_OOKLA_DIR = paths.default_ookla_dir()
DEFAULT_OOKLA_DATE = "2026-07-01"


class UsageError(ValueError):
    """Raised when a command argument fails validation."""


def cmd_fetch(args) -> int:
    return _cmd_fetch(args, extra_sources=_fetch_extra_sources)


def _finite_number(value, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise UsageError(f"{name} must be a number") from None
    if isinstance(value, bool) or not math.isfinite(number):
        raise UsageError(f"{name} must be a finite number")
    return number


def _validate_args(args) -> None:
    if args.command != "show":
        parse_states(args.states)
    if hasattr(args, "wage"):
        if _finite_number(args.wage, "--wage") <= 0:
            raise UsageError("--wage must be more than zero")
    if hasattr(args, "hours"):
        if _finite_number(args.hours, "--hours") <= 0:
            raise UsageError("--hours must be more than zero")
    if hasattr(args, "rent_share"):
        share = _finite_number(args.rent_share, "--rent-share")
        if share <= 0 or share >= 1:
            raise UsageError("--rent-share must be more than zero and less than one")
    if hasattr(args, "min_pop") and args.min_pop < 0:
        raise UsageError("--min-pop must be zero or more")
    if hasattr(args, "top") and args.top < 0:
        raise UsageError("--top must be zero or more")
    if hasattr(args, "max_age") and args.max_age < 0:
        raise UsageError("--max-age must be zero or more")
    if hasattr(args, "timeout") and args.timeout is not None and args.timeout < 1:
        raise UsageError("--timeout must be one second or more")
    if hasattr(args, "max_cost") and args.max_cost is not None:
        if _finite_number(args.max_cost, "--max-cost") < 0:
            raise UsageError("--max-cost must be zero or more")
    for name in ("crime_year", "year"):
        if hasattr(args, name) and getattr(args, name) < 1:
            raise UsageError(f"--{name.replace('_', '-')} must be one or more")
    if hasattr(args, "ookla_date"):
        try:
            ookla.validate_date(args.ookla_date)
        except ValueError as exc:
            raise UsageError(str(exc)) from None


def main(argv: list[str] | None = None) -> int:
    default_db = str(paths.default_db())
    parser = argparse.ArgumentParser(
        prog="places", description="Rank US places for relocation criteria."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="fetch data into the SQLite cache")
    p_fetch.add_argument("--states", default=state_meta.DEFAULT_STATES_TEXT)
    p_fetch.add_argument("--db", default=default_db)
    p_fetch.add_argument("--gazetteer", default=str(paths.default_gazetteer()))
    p_fetch.add_argument("--crime-year", type=int, default=2024)
    p_fetch.add_argument("--min-pop", type=int, default=0)
    p_fetch.add_argument("--cbsa", default=str(paths.default_cbsa()))
    p_fetch.set_defaults(func=cmd_fetch)

    p_internet = sub.add_parser("internet", help="fetch FCC and Ookla internet data")
    p_internet.add_argument("--states", default=state_meta.DEFAULT_STATES_TEXT)
    p_internet.add_argument("--db", default=default_db)
    p_internet.add_argument("--ookla-dir", default=str(paths.default_ookla_dir()))
    p_internet.add_argument("--ookla-date", default=DEFAULT_OOKLA_DATE)
    p_internet.set_defaults(func=cmd_internet)

    p_access = sub.add_parser(
        "access", help="download OSM extracts and compute amenities and commutability"
    )
    p_access.add_argument("--states", default=state_meta.DEFAULT_STATES_TEXT)
    p_access.add_argument("--db", default=default_db)
    p_access.add_argument("--osm-dir", default=str(paths.default_osm_dir()))
    p_access.set_defaults(func=cmd_access)

    p_rank = sub.add_parser("rank", help="score and rank cached places")
    p_rank.add_argument("--states", default=state_meta.DEFAULT_STATES_TEXT)
    p_rank.add_argument("--wage", type=float, default=20.0)
    p_rank.add_argument("--hours", type=float, default=40.0)
    p_rank.add_argument("--rent-share", type=float, default=0.30)
    p_rank.add_argument("--min-pop", type=int, default=0)
    p_rank.add_argument("--exclude-zero-rent", action="store_true")
    p_rank.add_argument("--db", default=default_db)
    p_rank.add_argument("--config", default=None)
    p_rank.add_argument("--out", default=None)
    p_rank.set_defaults(func=cmd_rank)

    p_rent = sub.add_parser("rent", help="fetch zillow 1-bedroom asking rents for top places")
    p_rent.add_argument("--states", default=state_meta.DEFAULT_STATES_TEXT)
    p_rent.add_argument("--top", type=int, default=100)
    p_rent.add_argument("--wage", type=float, default=20.0)
    p_rent.add_argument("--hours", type=float, default=40.0)
    p_rent.add_argument("--rent-share", type=float, default=0.30)
    p_rent.add_argument("--min-pop", type=int, default=0)
    p_rent.add_argument("--max-age", type=int, default=7)
    p_rent.add_argument("--max-cost", type=float, default=None)
    p_rent.add_argument("--refresh", action="store_true")
    p_rent.add_argument("--dry-run", action="store_true")
    p_rent.add_argument("--db", default=default_db)
    p_rent.add_argument("--config", default=None)
    p_rent.set_defaults(func=cmd_rent)

    p_verify = sub.add_parser(
        "verify-crime", help="verify crime rates for top places with a lookup provider"
    )
    p_verify.add_argument("--states", default=state_meta.DEFAULT_STATES_TEXT)
    p_verify.add_argument("--top", type=int, default=100)
    p_verify.add_argument("--wage", type=float, default=20.0)
    p_verify.add_argument("--hours", type=float, default=40.0)
    p_verify.add_argument("--rent-share", type=float, default=0.30)
    p_verify.add_argument("--min-pop", type=int, default=0)
    p_verify.add_argument("--year", type=int, default=2024)
    p_verify.add_argument("--max-age", type=int, default=30)
    p_verify.add_argument("--timeout", type=int, default=None)
    p_verify.add_argument("--provider", choices=("file", "command", "pi", "none"), default=None)
    p_verify.add_argument("--lookup-file", default=None)
    p_verify.add_argument("--command", default=None)
    p_verify.add_argument("--pi", default=None)
    p_verify.add_argument("--refresh", action="store_true")
    p_verify.add_argument("--dry-run", action="store_true")
    p_verify.add_argument("--db", default=default_db)
    p_verify.add_argument("--config", default=None)
    p_verify.set_defaults(func=cmd_verify_crime)

    p_refresh = sub.add_parser(
        "refresh-crime", help="refetch fbi crime summaries and quality fields for cached places"
    )
    p_refresh.add_argument("--states", default=state_meta.DEFAULT_STATES_TEXT)
    p_refresh.add_argument("--year", type=int, default=2024)
    p_refresh.add_argument("--db", default=default_db)
    p_refresh.set_defaults(func=cmd_refresh_crime)

    p_show = sub.add_parser("show", help="show one place with sources")
    p_show.add_argument("name")
    p_show.add_argument("--db", default=default_db)
    p_show.set_defaults(func=cmd_show)

    args = parser.parse_args(argv)
    try:
        _validate_args(args)
        return args.func(args)
    except (StateError, UsageError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (keys.MissingKeyError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
