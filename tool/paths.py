"""Resolve project data, config, and env file paths from the working directory or PLACES_HOME."""
from __future__ import annotations

import os
from pathlib import Path

HOME_ENV = "PLACES_HOME"


def home() -> Path:
    """Return the project home directory. PLACES_HOME overrides the working directory."""
    override = os.environ.get(HOME_ENV)
    if override and override.strip():
        return Path(override).expanduser()
    return Path.cwd()


def data_dir() -> Path:
    return home() / "data"


def default_db() -> Path:
    return data_dir() / "places.sqlite"


def default_gazetteer() -> Path:
    return data_dir() / "gazetteer.csv"


def default_osm_dir() -> Path:
    return data_dir() / "osm"


def default_cbsa() -> Path:
    return data_dir() / "list1_2023.xlsx"


def default_ookla_dir() -> Path:
    return data_dir() / "ookla"


def default_crime_lookup() -> Path:
    return data_dir() / "crime_lookup.json"


def default_config_file() -> Path:
    return home() / "config.toml"


def default_key_file() -> Path:
    override = os.environ.get("PLACES_ENV_FILE")
    if override and override.strip():
        return Path(override).expanduser()
    return home() / ".env"
