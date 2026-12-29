"""Load API keys from the environment and a project-local env file. Never print a key value."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from tool import paths

DEFAULT_KEY_FILE = paths.default_key_file()
EXPORT_RE = re.compile(r"^export\s+(?=[A-Za-z_][A-Za-z0-9_]*\s*=)")
INLINE_COMMENT_RE = re.compile(r"\s+#")
WARNED_FILES: set[str] = set()

SIGNUP = {
    "CENSUS_API_KEY": "https://api.census.gov/data/key_signup.html",
    "BEA_API_KEY": "https://apps.bea.gov/api/signup/",
    "FBI_API_KEY": "https://api.data.gov/signup/",
    "HUDUSER_API_KEY": "https://www.huduser.gov/hudapi/public/register?comingfrom=1",
    "FCC_API_USERNAME": "https://broadbandmap.fcc.gov/login",
    "FCC_API_HASH": "https://broadbandmap.fcc.gov/login",
    "APIFY_API_KEY": "https://console.apify.com/settings/integrations",
}


class MissingKeyError(Exception):
    pass


def default_key_file() -> Path:
    return paths.default_key_file()


def _quote_value(value: str) -> str | None:
    if not value or value[0] not in ("'", '"'):
        return None
    quote = value[0]
    index = 1
    while index < len(value):
        if value[index] == quote:
            return value[1:index]
        index += 1
    return None


def _value(text: str) -> str:
    raw = text.strip()
    quoted = _quote_value(raw)
    if quoted is not None:
        return quoted
    match = INLINE_COMMENT_RE.search(raw)
    if match:
        raw = raw[: match.start()]
    return raw.strip()


def parse_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        line = EXPORT_RE.sub("", line)
        name, value = line.split("=", 1)
        name = name.strip()
        if not name:
            continue
        out[name] = _value(value)
    return out


def _warn_permissions(path: Path) -> None:
    if os.name != "posix":
        return
    key = str(path)
    if key in WARNED_FILES:
        return
    try:
        mode = path.stat().st_mode
    except OSError:
        return
    if mode & 0o077:
        WARNED_FILES.add(key)
        print(
            f"warning: env file {path} has group or other permission bits set. Use chmod 600 {path}.",
            file=sys.stderr,
        )


def load_keys(path: Path | None = None) -> dict[str, str]:
    env_path = Path(path) if path is not None else default_key_file()
    _warn_permissions(env_path)
    keys = parse_env_file(env_path)
    for name in set(SIGNUP) | set(keys):
        if name in os.environ:
            keys[name] = os.environ[name]
    return keys


def require_key(name: str, path: Path | None = None) -> str:
    env_path = Path(path) if path is not None else default_key_file()
    if os.environ.get(name):
        return os.environ[name]
    keys = load_keys(env_path)
    value = keys.get(name)
    if not value:
        site = SIGNUP.get(name, "the provider site")
        raise MissingKeyError(
            f"{name} is not set. Get it at {site} and add it to {env_path} or set it in the environment"
        )
    return value
