"""Load API keys from the user's env file. Never print a key value."""
from __future__ import annotations

import os
from pathlib import Path

DEFAULT_KEY_FILE = Path.home() / ".env"

SIGNUP = {
    "CENSUS_API_KEY": "https://api.census.gov/data/key_signup.html",
    "BEA_API_KEY": "https://apps.bea.gov/api/signup/",
    "FBI_API_KEY": "https://api.data.gov/signup/",
    "HUDUSER_API_KEY": "https://www.huduser.gov/hudapi/public/register?comingfrom=1",
    "WALKSCORE_API_KEY": "https://www.walkscore.com/professional/api-sign-up.php",
    "FCC_API_USERNAME": "https://broadbandmap.fcc.gov/login",
    "FCC_API_HASH": "https://broadbandmap.fcc.gov/login",
    "APIFY_API_KEY": "https://console.apify.com/settings/integrations",
}


class MissingKeyError(Exception):
    pass


def parse_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        out[name.strip()] = value.strip().strip("'\"")
    return out


def load_keys(path: Path = DEFAULT_KEY_FILE) -> dict[str, str]:
    keys = parse_env_file(path)
    for name in set(SIGNUP) | set(keys):
        if name in os.environ:
            keys[name] = os.environ[name]
    return keys


def require_key(name: str, path: Path = DEFAULT_KEY_FILE) -> str:
    keys = load_keys(path)
    value = keys.get(name)
    if not value:
        site = SIGNUP.get(name, "the provider site")
        raise MissingKeyError(f"{name} is not set. Get it at {site} and add it to {path}")
    return value
