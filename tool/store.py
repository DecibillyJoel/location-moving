"""SQLite cache for fetched place data."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS places (
    geoid TEXT PRIMARY KEY,
    state TEXT,
    name TEXT,
    lat REAL,
    lon REAL,
    population INTEGER,
    land_area_sqmi REAL,
    median_rent REAL,
    median_income REAL,
    median_age REAL,
    acs_year TEXT
);
CREATE TABLE IF NOT EXISTS walkability (
    geoid TEXT PRIMARY KEY,
    nat_walk_ind REAL,
    block_group TEXT,
    transit_dist_m REAL,
    transit_freq REAL
);
CREATE TABLE IF NOT EXISTS amenities (
    geoid TEXT PRIMARY KEY,
    coffee INTEGER,
    food_drink INTEGER,
    shops INTEGER,
    fitness INTEGER,
    parks INTEGER,
    entertainment INTEGER,
    nightlife INTEGER,
    social INTEGER,
    music INTEGER,
    gaming INTEGER,
    tech INTEGER,
    nerd INTEGER,
    essentials INTEGER,
    grocery_walk_m REAL,
    pharmacy_walk_m REAL,
    transit_walk_m REAL
);
CREATE TABLE IF NOT EXISTS crime (
    geoid TEXT PRIMARY KEY,
    ori TEXT,
    agency_name TEXT,
    agency_type TEXT,
    crime_scope TEXT,
    violent_crimes INTEGER,
    agency_population INTEGER,
    violent_rate REAL,
    year TEXT,
    months_reported INTEGER,
    participated_population INTEGER,
    property_crimes INTEGER,
    property_rate REAL,
    property_months_reported INTEGER,
    property_participated_population INTEGER
);
CREATE TABLE IF NOT EXISTS crime_web (
    geoid TEXT PRIMARY KEY,
    year TEXT,
    violent_crimes INTEGER,
    population INTEGER,
    rate_per_100k REAL,
    scope TEXT,
    source_name TEXT,
    source_url TEXT,
    notes TEXT,
    status TEXT,
    fetched_at TEXT,
    property_crimes INTEGER,
    property_population INTEGER,
    property_rate_per_100k REAL,
    property_scope TEXT,
    property_source_name TEXT,
    property_source_url TEXT
);
CREATE TABLE IF NOT EXISTS bea_rpp (
    state TEXT PRIMARY KEY,
    rpp REAL,
    year TEXT
);
CREATE TABLE IF NOT EXISTS fmr (
    county_fips TEXT PRIMARY KEY,
    state TEXT,
    fmr_1br REAL,
    fmr_2br REAL,
    year TEXT
);
CREATE TABLE IF NOT EXISTS county_cbsa (
    county_fips TEXT PRIMARY KEY,
    cbsa_code TEXT,
    cbsa_title TEXT,
    cbsa_type TEXT
);
CREATE TABLE IF NOT EXISTS rpp_parts (
    geo_fips TEXT NOT NULL,
    level TEXT NOT NULL,
    name TEXT,
    goods REAL,
    utilities REAL,
    services_other REAL,
    year TEXT,
    PRIMARY KEY (level, geo_fips)
);
CREATE TABLE IF NOT EXISTS internet (
    geoid TEXT PRIMARY KEY,
    wired_share REAL,
    fast_share REAL,
    latency_ms REAL,
    download_kbps REAL,
    upload_kbps REAL,
    tests INTEGER,
    fcc_as_of TEXT,
    ookla_quarter TEXT
);
CREATE TABLE IF NOT EXISTS zillow_rent (
    geoid TEXT PRIMARY KEY,
    rent_1br REAL,
    low_1br REAL,
    high_1br REAL,
    listings_1br INTEGER,
    url TEXT,
    fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS fetch_log (
    source TEXT,
    scope TEXT,
    fetched_at TEXT,
    PRIMARY KEY (source, scope)
);
"""

DATA_TABLES = {
    "places",
    "walkability",
    "crime",
    "bea_rpp",
    "amenities",
    "fmr",
    "county_cbsa",
    "rpp_parts",
    "internet",
    "zillow_rent",
    "crime_web",
}
WALKABILITY_NEW_COLUMNS = ("transit_dist_m", "transit_freq")
AMENITIES_NEW_COLUMNS = ("nightlife", "social", "music", "gaming", "tech", "nerd")
CRIME_NEW_COLUMNS = (
    ("months_reported", "INTEGER"),
    ("participated_population", "INTEGER"),
    ("property_crimes", "INTEGER"),
    ("property_rate", "REAL"),
    ("property_months_reported", "INTEGER"),
    ("property_participated_population", "INTEGER"),
)
CRIME_WEB_NEW_COLUMNS = (
    ("property_crimes", "INTEGER"),
    ("property_population", "INTEGER"),
    ("property_rate_per_100k", "REAL"),
    ("property_scope", "TEXT"),
    ("property_source_name", "TEXT"),
    ("property_source_url", "TEXT"),
)


class DatabaseError(RuntimeError):
    """Raised when a database cannot be opened or read."""


def connect(path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    path = Path(path)
    if read_only:
        if not path.exists():
            raise DatabaseError(f"database not found: {path}")
        uri = f"{path.resolve().as_uri()}?mode=ro"
        try:
            conn = sqlite3.connect(uri, uri=True)
        except sqlite3.Error as exc:
            raise DatabaseError(f"cannot open database {path}: {exc}") from None
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout = 5000")
        except BaseException:
            conn.close()
            raise
        return conn
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        try:
            conn.execute("PRAGMA journal_mode = WAL")
        except sqlite3.Error:
            pass
        conn.executescript(SCHEMA)
        place_names = {row["name"] for row in conn.execute("PRAGMA table_info(places)")}
        for column in ("median_age", "land_area_sqmi"):
            if column not in place_names:
                conn.execute(f"ALTER TABLE places ADD COLUMN {column} REAL")
        names = {row["name"] for row in conn.execute("PRAGMA table_info(walkability)")}
        for column in WALKABILITY_NEW_COLUMNS:
            if column not in names:
                conn.execute(f"ALTER TABLE walkability ADD COLUMN {column} REAL")
        amenity_names = {row["name"] for row in conn.execute("PRAGMA table_info(amenities)")}
        for column in AMENITIES_NEW_COLUMNS:
            if column not in amenity_names:
                conn.execute(f"ALTER TABLE amenities ADD COLUMN {column} INTEGER")
        crime_names = {row["name"] for row in conn.execute("PRAGMA table_info(crime)")}
        for column, kind in CRIME_NEW_COLUMNS:
            if column not in crime_names:
                conn.execute(f"ALTER TABLE crime ADD COLUMN {column} {kind}")
        web_names = {row["name"] for row in conn.execute("PRAGMA table_info(crime_web)")}
        for column, kind in CRIME_WEB_NEW_COLUMNS:
            if column not in web_names:
                conn.execute(f"ALTER TABLE crime_web ADD COLUMN {column} {kind}")
        conn.commit()
    except BaseException:
        conn.close()
        raise
    return conn


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def upsert(
    conn: sqlite3.Connection,
    table: str,
    rows: list[dict],
    keys: tuple[str, ...],
    *,
    commit: bool = True,
) -> int:
    if table not in DATA_TABLES:
        raise ValueError(f"unknown table: {table}")
    if not rows:
        return 0
    schema = _table_columns(conn, table)
    if not schema:
        raise ValueError(f"unknown table: {table}")
    if not keys:
        raise ValueError("upsert needs at least one key column")
    for key in keys:
        if key not in schema:
            raise ValueError(f"unknown key column for table {table}: {key}")
    columns: list[str] = []
    for row in rows:
        for name in row:
            if name not in schema:
                raise ValueError(f"unknown column for table {table}: {name}")
            if name not in columns:
                columns.append(name)
    missing_keys = [key for key in keys if key not in columns]
    if missing_keys:
        raise ValueError(f"missing key column for table {table}: {missing_keys[0]}")
    placeholders = ", ".join("?" for _ in columns)
    updates = ", ".join(f"{c} = excluded.{c}" for c in columns if c not in keys)
    if updates:
        conflict = f"DO UPDATE SET {updates}"
    else:
        conflict = "DO NOTHING"
    sql = (
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders}) "
        f"ON CONFLICT ({', '.join(keys)}) {conflict}"
    )
    conn.executemany(sql, [[row.get(c) for c in columns] for row in rows])
    if commit:
        conn.commit()
    return len(rows)


@contextmanager
def transaction(conn: sqlite3.Connection):
    """Group several writes into one transaction."""
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    else:
        conn.commit()


@contextmanager
def open_db(path: Path, *, read_only: bool = False):
    conn = connect(path, read_only=read_only)
    try:
        yield conn
    finally:
        conn.close()


def _cost_index(row: dict | None) -> float | None:
    """Mean of the three components. None when the row is missing or any component is None."""
    if not row:
        return None
    parts = (row["goods"], row["utilities"], row["services_other"])
    if any(value is None for value in parts):
        return None
    return sum(parts) / 3


def _cost_for(
    cbsa_map: dict, rpp_map: dict, block_group: str | None
) -> tuple[float | None, str | None]:
    """Return (index, level) in the order metro, nonmetropolitan portion, state."""
    if not block_group:
        return None, None
    county_fips = block_group[:5]
    state_fips = block_group[:2]
    cbsa = cbsa_map.get(county_fips)
    if cbsa and cbsa["cbsa_type"] == "Metropolitan Statistical Area":
        index = _cost_index(rpp_map.get(("msa", cbsa["cbsa_code"])))
        if index is not None:
            return index, "msa"
    for level, geo_fips in (("portion", f"{state_fips}999"), ("state", f"{state_fips}000")):
        index = _cost_index(rpp_map.get((level, geo_fips)))
        if index is not None:
            return index, level
    return None, None


def places(conn: sqlite3.Connection, states: list[str] | None = None) -> list[dict]:
    try:
        return _places(conn, states)
    except sqlite3.Error as exc:
        raise DatabaseError(f"cannot read database: {exc}") from None


def _places(conn: sqlite3.Connection, states: list[str] | None = None) -> list[dict]:
    sql = (
        "SELECT p.*, w.nat_walk_ind, w.block_group, w.transit_dist_m, w.transit_freq, "
        "a.coffee, a.food_drink, a.shops, a.fitness, a.parks, a.entertainment, "
        "a.nightlife, a.social, a.music, a.gaming, a.tech, a.nerd, "
        "a.essentials, a.grocery_walk_m, a.pharmacy_walk_m, a.transit_walk_m, "
        "c.violent_rate, c.ori, "
        "c.agency_name, c.crime_scope, c.year AS crime_year, "
        "c.months_reported AS crime_months_reported, "
        "c.participated_population AS crime_participated_population, "
        "c.agency_population AS crime_agency_population, "
        "c.property_rate, c.property_crimes, c.property_months_reported, "
        "c.property_participated_population, "
        "cw.rate_per_100k AS crime_web_rate, cw.violent_crimes AS crime_web_violent, "
        "cw.population AS crime_web_population, cw.scope AS crime_web_scope, "
        "cw.source_name AS crime_web_source, cw.source_url AS crime_web_url, "
        "cw.fetched_at AS crime_web_fetched_at, "
        "cw.property_crimes AS property_web_crimes, "
        "cw.property_population AS property_web_population, "
        "cw.property_rate_per_100k AS property_web_rate, "
        "cw.property_scope AS property_web_scope, "
        "cw.property_source_name AS property_web_source, "
        "cw.property_source_url AS property_web_url, "
        "i.wired_share, i.fast_share, i.latency_ms, i.download_kbps, i.upload_kbps, i.tests, "
        "z.rent_1br AS zillow_rent_1br, z.low_1br AS zillow_low_1br, "
        "z.high_1br AS zillow_high_1br, z.listings_1br AS zillow_listings_1br, "
        "z.url AS zillow_url, z.fetched_at AS zillow_fetched_at "
        "FROM places p "
        "LEFT JOIN walkability w ON w.geoid = p.geoid "
        "LEFT JOIN amenities a ON a.geoid = p.geoid "
        "LEFT JOIN crime c ON c.geoid = p.geoid "
        "LEFT JOIN internet i ON i.geoid = p.geoid "
        "LEFT JOIN zillow_rent z ON z.geoid = p.geoid "
        "LEFT JOIN crime_web cw ON cw.geoid = p.geoid"
    )
    params: list[str] = []
    if states is not None:
        if not states:
            return []
        marks = ", ".join("?" for _ in states)
        sql += f" WHERE p.state IN ({marks})"
        params = list(states)
    sql += " ORDER BY p.name"
    fmr_map = {row["county_fips"]: row for row in conn.execute("SELECT * FROM fmr")}
    cbsa_map = {row["county_fips"]: row for row in conn.execute("SELECT * FROM county_cbsa")}
    rpp_map = {
        (row["level"], row["geo_fips"]): row for row in conn.execute("SELECT * FROM rpp_parts")
    }
    result = []
    for row in conn.execute(sql, params).fetchall():
        record = dict(row)
        block_group = record.get("block_group")
        county_fips = block_group[:5] if block_group else None
        fmr = fmr_map.get(county_fips) if county_fips else None
        record["fmr_1br"] = fmr["fmr_1br"] if fmr else None
        record["fmr_2br"] = fmr["fmr_2br"] if fmr else None
        record["fmr_year"] = fmr["year"] if fmr else None
        record["cost_index"], record["cost_level"] = _cost_for(cbsa_map, rpp_map, block_group)
        result.append(record)
    return result


def log_fetch(
    conn: sqlite3.Connection, source: str, scope: str, at: str, *, commit: bool = True
) -> None:
    conn.execute(
        "INSERT INTO fetch_log (source, scope, fetched_at) VALUES (?, ?, ?) "
        "ON CONFLICT (source, scope) DO UPDATE SET fetched_at = excluded.fetched_at",
        (source, scope, at),
    )
    if commit:
        conn.commit()


def last_fetch(conn: sqlite3.Connection, source: str, scope: str) -> str | None:
    row = conn.execute(
        "SELECT fetched_at FROM fetch_log WHERE source = ? AND scope = ?", (source, scope)
    ).fetchone()
    return row["fetched_at"] if row else None


def state_rpp(conn: sqlite3.Connection, state_name: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM bea_rpp WHERE state = ?", (state_name,)).fetchone()
