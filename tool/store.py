"""SQLite cache for fetched place data."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS places (
    geoid TEXT PRIMARY KEY,
    state TEXT,
    name TEXT,
    lat REAL,
    lon REAL,
    population INTEGER,
    median_rent REAL,
    median_income REAL,
    acs_year TEXT
);
CREATE TABLE IF NOT EXISTS walkability (
    geoid TEXT PRIMARY KEY,
    nat_walk_ind REAL,
    block_group TEXT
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
    year TEXT
);
CREATE TABLE IF NOT EXISTS bea_rpp (
    state TEXT PRIMARY KEY,
    rpp REAL,
    year TEXT
);
CREATE TABLE IF NOT EXISTS fetch_log (
    source TEXT,
    scope TEXT,
    fetched_at TEXT,
    PRIMARY KEY (source, scope)
);
"""

DATA_TABLES = {"places", "walkability", "crime", "bea_rpp"}


def connect(path: Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def upsert(conn: sqlite3.Connection, table: str, rows: list[dict], keys: tuple[str, ...]) -> int:
    if table not in DATA_TABLES:
        raise ValueError(f"unknown table: {table}")
    if not rows:
        return 0
    columns = list(rows[0].keys())
    placeholders = ", ".join("?" for _ in columns)
    updates = ", ".join(f"{c} = excluded.{c}" for c in columns if c not in keys)
    sql = (
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders}) "
        f"ON CONFLICT ({', '.join(keys)}) DO UPDATE SET {updates}"
    )
    conn.executemany(sql, [[row.get(c) for c in columns] for row in rows])
    conn.commit()
    return len(rows)


def places(conn: sqlite3.Connection, states: list[str] | None = None) -> list[sqlite3.Row]:
    sql = (
        "SELECT p.*, w.nat_walk_ind, w.block_group, c.violent_rate, c.ori, "
        "c.agency_name, c.crime_scope, c.year AS crime_year "
        "FROM places p "
        "LEFT JOIN walkability w ON w.geoid = p.geoid "
        "LEFT JOIN crime c ON c.geoid = p.geoid"
    )
    params: list[str] = []
    if states:
        marks = ", ".join("?" for _ in states)
        sql += f" WHERE p.state IN ({marks})"
        params = list(states)
    sql += " ORDER BY p.name"
    return conn.execute(sql, params).fetchall()


def log_fetch(conn: sqlite3.Connection, source: str, scope: str, at: str) -> None:
    conn.execute(
        "INSERT INTO fetch_log (source, scope, fetched_at) VALUES (?, ?, ?) "
        "ON CONFLICT (source, scope) DO UPDATE SET fetched_at = excluded.fetched_at",
        (source, scope, at),
    )
    conn.commit()


def last_fetch(conn: sqlite3.Connection, source: str, scope: str) -> str | None:
    row = conn.execute(
        "SELECT fetched_at FROM fetch_log WHERE source = ? AND scope = ?", (source, scope)
    ).fetchone()
    return row["fetched_at"] if row else None


def state_rpp(conn: sqlite3.Connection, state_name: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM bea_rpp WHERE state = ?", (state_name,)).fetchone()
