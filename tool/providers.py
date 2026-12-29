"""Generic command and local-file helpers for pluggable lookup providers."""
from __future__ import annotations

import csv
import json
import math
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from tool import net

INT_FIELDS = ("_crimes", "_population")
PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


class ProviderError(RuntimeError):
    pass


def _split_windows_command_line(template: str) -> list[str]:
    """Split a command line with the Windows quoting rules."""
    tokens: list[str] = []
    current: list[str] = []
    in_token = False
    in_quotes = False
    index = 0
    length = len(template)
    while index < length:
        char = template[index]
        if char == "\\":
            count = 0
            while index < length and template[index] == "\\":
                count += 1
                index += 1
            if index < length and template[index] == '"':
                current.append("\\" * (count // 2))
                if count % 2:
                    current.append('"')
                else:
                    in_quotes = not in_quotes
                in_token = True
                index += 1
            else:
                current.append("\\" * count)
                in_token = True
            continue
        if char == '"':
            if in_quotes and index + 1 < length and template[index + 1] == '"':
                current.append('"')
                in_token = True
                index += 2
                continue
            in_quotes = not in_quotes
            in_token = True
            index += 1
            continue
        if char in " \t" and not in_quotes:
            if in_token:
                tokens.append("".join(current))
                current = []
                in_token = False
            index += 1
            continue
        current.append(char)
        in_token = True
        index += 1
    if in_quotes:
        raise ValueError("unmatched quote")
    if in_token:
        tokens.append("".join(current))
    return tokens


def render_command(
    template: str | list[str], context: dict[str, object], *, windows: bool | None = None
) -> list[str]:
    """Fill placeholders in a command template. The command never runs through a shell."""
    if isinstance(template, str):
        use_windows = (os.name == "nt") if windows is None else windows
        try:
            if use_windows:
                tokens = _split_windows_command_line(template)
            else:
                tokens = shlex.split(template)
        except ValueError:
            raise ProviderError("command template has an unmatched quote") from None
    else:
        tokens = list(template)
    if not tokens:
        raise ProviderError("command template is empty")
    if not str(tokens[0]).strip():
        raise ProviderError("command template has an empty executable")
    def replace(match: re.Match) -> str:
        key = match.group(1)
        if key not in context:
            raise ProviderError(f"command template has unknown placeholder: {key}")
        return str(context[key])

    return [PLACEHOLDER_RE.sub(replace, str(token)) for token in tokens]


def resolve_executable(command: list[str], *, windows: bool | None = None) -> list[str]:
    """Resolve the program on Windows so .cmd and .bat shims start through Popen."""
    if not command:
        return command
    use_windows = (os.name == "nt") if windows is None else windows
    if not use_windows:
        return command
    resolved = shutil.which(str(command[0]))
    if not resolved:
        return command
    return [resolved, *command[1:]]


def run_command(command: list[str], timeout: int) -> str:
    command = resolve_executable(command)
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=(os.name == "posix"),
            env=net.clean_child_env(),
        )
    except FileNotFoundError:
        raise ProviderError(f"command not found: {command[0]}") from None
    except PermissionError:
        raise ProviderError(f"command is not executable: {command[0]}") from None
    except OSError as exc:
        raise ProviderError(f"command failed to start: {type(exc).__name__}") from None
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        net.kill_process_tree(process)
        try:
            process.communicate(timeout=2)
        except Exception:
            pass
        raise ProviderError(f"command timed out after {timeout}s") from None
    if process.returncode != 0:
        detail = net.scrub_secrets((stderr or stdout or "").strip()[:200])
        raise ProviderError(f"command exited with status {process.returncode}: {detail}")
    return stdout


def _number(value: str | None):
    if value is None or not value.strip():
        return None
    text = value.strip()
    if text.lower() in {"null", "none"}:
        return None
    try:
        return float(text)
    except ValueError:
        return value


def normalize_record(row: dict) -> dict:
    out = {}
    for key, value in row.items():
        if not isinstance(key, str):
            continue
        if isinstance(value, str):
            text = value.strip()
            if text == "" or text.lower() in {"null", "none"}:
                out[key] = None
                continue
            if key == "year" or key in {"geoid", "state", "name", "place", "place_name"}:
                out[key] = text
                continue
            if key.endswith(INT_FIELDS) or key.endswith("rate_per_100k") or key == "population":
                number = _number(text)
                out[key] = number
                continue
            out[key] = text
        else:
            out[key] = value
    for key, value in list(out.items()):
        if (
            (key.endswith(INT_FIELDS) or key == "population")
            and isinstance(value, float)
            and math.isfinite(value)
        ):
            out[key] = int(value)
    return out


def read_table(path: str | Path) -> list[dict]:
    """Read a list of records from a JSON or CSV lookup file."""
    path = Path(path)
    if not path.exists():
        raise ProviderError(f"lookup file not found: {path}")
    try:
        if path.suffix.lower() == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                rows = data
            elif isinstance(data, dict) and isinstance(data.get("records"), list):
                rows = data["records"]
            elif isinstance(data, dict):
                rows = []
                for key, value in data.items():
                    if isinstance(value, dict):
                        rows.append({"geoid": key, **value})
            else:
                raise ProviderError(f"JSON lookup file must hold a list or object: {path}")
            return [normalize_record(row) for row in rows if isinstance(row, dict)]
        with path.open(newline="", encoding="utf-8-sig") as handle:
            return [normalize_record(row) for row in csv.DictReader(handle)]
    except ProviderError:
        raise
    except (OSError, ValueError, csv.Error) as exc:
        raise ProviderError(f"cannot read lookup file {path}: {type(exc).__name__}: {exc}") from None
