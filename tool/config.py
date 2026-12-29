"""Load the optional TOML config for weights, scoring thresholds, and providers."""
from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tool import paths, score
from tool.sources.crime_web import HARNESSES

DEFAULT_CONFIG_FILE = paths.default_config_file()
DEFAULT_CRIME_LOOKUP = paths.default_crime_lookup()

SCORING_FIELDS = (
    "crime_rate_plateau",
    "crime_rate_ceiling",
    "property_crime_rate_plateau",
    "property_crime_rate_ceiling",
    "rent_zero_share",
    "age_zero_low",
    "age_best_low",
    "age_best_high",
    "age_zero_high",
    "density_zero_low",
    "density_best_low",
    "density_best_high",
    "density_zero_high",
)
PROVIDER_MODES = ("file", "command", *HARNESSES, "none")


class ConfigError(RuntimeError):
    pass


@dataclass
class Config:
    weights: dict[str, float] = field(default_factory=lambda: dict(score.DEFAULT_WEIGHTS))
    params: score.ScoreParams = field(default_factory=score.ScoreParams)
    crime_web: dict[str, Any] = field(default_factory=dict)


def _number(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ConfigError(f"{name} must be a finite number")
    return number


def _weights(raw: Any) -> dict[str, float]:
    weights = dict(score.DEFAULT_WEIGHTS)
    if raw is None:
        return weights
    if not isinstance(raw, dict):
        raise ConfigError("[weights] must be a table")
    for key, value in raw.items():
        if key not in score.DEFAULT_WEIGHTS:
            valid = ", ".join(sorted(score.DEFAULT_WEIGHTS))
            raise ConfigError(f"unknown metric in [weights]: {key}. Valid metrics: {valid}")
        number = _number(value, f"weights.{key}")
        if number < 0:
            raise ConfigError(f"weights.{key} must be zero or more")
        weights[key] = number
    return weights


def _scoring(raw: Any, amenities_raw: Any) -> score.ScoreParams:
    values: dict[str, Any] = {
        name: getattr(score.ScoreParams(), name) for name in SCORING_FIELDS
    }
    if raw is not None:
        if not isinstance(raw, dict):
            raise ConfigError("[scoring] must be a table")
        for key, value in raw.items():
            if key not in SCORING_FIELDS:
                raise ConfigError(f"unknown setting in [scoring]: {key}")
            values[key] = _number(value, f"scoring.{key}")
    targets = dict(score.AMENITY_TARGETS)
    if amenities_raw is not None:
        if not isinstance(amenities_raw, dict):
            raise ConfigError("[amenities] must be a table")
        for key, value in amenities_raw.items():
            if key not in score.AMENITY_TARGETS:
                valid = ", ".join(score.AMENITY_TARGETS)
                raise ConfigError(f"unknown category in [amenities]: {key}. Valid categories: {valid}")
            target = _number(value, f"amenities.{key}")
            if target <= 0:
                raise ConfigError(f"amenities.{key} must be more than zero")
            targets[key] = target
    if values["crime_rate_ceiling"] <= values["crime_rate_plateau"]:
        raise ConfigError("scoring.crime_rate_ceiling must be more than crime_rate_plateau")
    if values["property_crime_rate_ceiling"] <= values["property_crime_rate_plateau"]:
        raise ConfigError(
            "scoring.property_crime_rate_ceiling must be more than property_crime_rate_plateau"
        )
    if not (
        values["age_zero_low"]
        < values["age_best_low"]
        <= values["age_best_high"]
        < values["age_zero_high"]
    ):
        raise ConfigError("scoring age limits must be zero_low < best_low <= best_high < zero_high")
    if not (
        values["density_zero_low"]
        < values["density_best_low"]
        <= values["density_best_high"]
        < values["density_zero_high"]
    ):
        raise ConfigError(
            "scoring density limits must be zero_low < best_low <= best_high < zero_high"
        )
    if values["rent_zero_share"] <= 0:
        raise ConfigError("scoring.rent_zero_share must be more than zero")
    return score.ScoreParams(**values, amenity_targets=targets)


def _crime_web(raw: Any, base: Path) -> dict[str, Any]:
    settings: dict[str, Any] = {
        "provider": "file",
        "file": str(paths.default_crime_lookup()),
        "command": None,
        "timeout": 180,
        "pi_path": "pi",
    }
    if raw is None:
        return settings
    if not isinstance(raw, dict):
        raise ConfigError("[crime_web] must be a table")
    allowed = {
        "provider",
        "file",
        "command",
        "timeout",
        *(f"{name}_path" for name in HARNESSES),
    }
    for key in raw:
        if key not in allowed:
            raise ConfigError(f"unknown setting in [crime_web]: {key}")
    if "provider" in raw:
        provider = raw["provider"]
        if provider not in PROVIDER_MODES:
            modes = ", ".join(PROVIDER_MODES)
            raise ConfigError(f"crime_web.provider must be one of: {modes}")
        settings["provider"] = provider
    if "file" in raw:
        file_value = raw["file"]
        if not isinstance(file_value, str) or not file_value:
            raise ConfigError("crime_web.file must be a path string")
        path = Path(file_value)
        settings["file"] = str(path if path.is_absolute() else base / path)
    if "command" in raw:
        command = raw["command"]
        if isinstance(command, list):
            if not command or not all(isinstance(part, str) for part in command):
                raise ConfigError("crime_web.command must be a non-empty list of strings")
        elif not isinstance(command, str) or not command.strip():
            raise ConfigError("crime_web.command must be a string or a list of strings")
        settings["command"] = command
    if "timeout" in raw:
        timeout = _number(raw["timeout"], "crime_web.timeout")
        if timeout < 1 or timeout != int(timeout):
            raise ConfigError("crime_web.timeout must be an integer of one or more seconds")
        settings["timeout"] = int(timeout)
    for name in HARNESSES:
        key = f"{name}_path"
        if key in raw:
            binary_path = raw[key]
            if not isinstance(binary_path, str) or not binary_path:
                raise ConfigError(f"crime_web.{key} must be a string")
            settings[key] = binary_path
    if settings["provider"] == "command" and not settings["command"]:
        raise ConfigError("crime_web.command is required when provider is command")
    return settings


def load_config(path: str | Path | None = None) -> Config:
    """Load a TOML config file. Without a path, load config.toml when it exists."""
    config_path: Path | None
    if path is not None:
        config_path = Path(path)
        if not config_path.exists():
            raise ConfigError(f"config file not found: {config_path}")
    else:
        default_path = paths.default_config_file()
        config_path = default_path if default_path.exists() else None
    if config_path is None:
        return Config(
            weights=dict(score.DEFAULT_WEIGHTS),
            params=score.ScoreParams(),
            crime_web=_crime_web(None, paths.home()),
        )
    try:
        data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"config file is not valid TOML: {config_path}: {exc}") from None
    except OSError as exc:
        raise ConfigError(f"cannot read config file: {config_path}: {exc}") from None
    allowed = {"weights", "scoring", "amenities", "crime_web"}
    for key in data:
        if key not in allowed:
            raise ConfigError(f"unknown top-level config section: {key}")
    return Config(
        weights=_weights(data.get("weights")),
        params=_scoring(data.get("scoring"), data.get("amenities")),
        crime_web=_crime_web(data.get("crime_web"), config_path.parent),
    )
