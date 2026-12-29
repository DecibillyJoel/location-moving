"""HTTP helpers with bounded retries, jitter, secret scrubbing, and safe text normalization."""
from __future__ import annotations

import os
import random
import re
import signal
import subprocess
import time
import urllib.parse

RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
DEFAULT_ATTEMPTS = 4
BACKOFF_BASE = 1.0
MAX_RETRY_DELAY = 30.0
MAX_URL_LENGTH = 500
RETRY_AFTER_CAP = 60.0

ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-_]")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SECRET_PARAM_RE = re.compile(
    r"(?i)\b(api[_-]?key|key|token|userid|hash_value|username|authorization)\s*([=:])\s*([^\s&\"']+)"
)

SENSITIVE_ENV_VARS = frozenset(
    {
        "CENSUS_API_KEY",
        "BEA_API_KEY",
        "FBI_API_KEY",
        "HUDUSER_API_KEY",
        "FCC_API_USERNAME",
        "FCC_API_HASH",
        "APIFY_API_KEY",
    }
)
SENSITIVE_ENV_SUFFIXES = ("_API_KEY", "_API_HASH", "_API_TOKEN", "_API_SECRET")


class HttpRequestError(RuntimeError):
    """Network or HTTP failure with a retryable flag and status when known."""

    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


def _status(response) -> int | None:
    status = getattr(response, "status_code", 200)
    if isinstance(status, bool) or not isinstance(status, int):
        return None
    return status


def _close_response(response) -> None:
    close = getattr(response, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _retry_after(response) -> float | None:
    headers = getattr(response, "headers", None)
    if not headers or not hasattr(headers, "get"):
        return None
    value = headers.get("Retry-After") or headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(0.0, float(str(value).strip()))
    except ValueError:
        return None


def backoff_delay(
    attempt: int,
    retry_after: float | None = None,
    base: float = BACKOFF_BASE,
    cap: float = MAX_RETRY_DELAY,
    rand=random.random,
) -> float:
    """Return a capped exponential delay with jitter. A Retry-After value takes priority."""
    if retry_after is not None:
        return min(cap, retry_after)
    raw = min(cap, base * (2 ** max(0, attempt)))
    return raw * (0.5 + 0.5 * rand())


def request_with_retry(
    url: str,
    *,
    http,
    kwargs: dict | None = None,
    attempts: int = DEFAULT_ATTEMPTS,
    label: str = "API request",
    sleep=None,
    retry_transport: bool = True,
    secrets=(),
):
    """Call http(url, **kwargs) with bounded retries for retryable statuses and transport errors.

    Error text never includes the URL or response body. Callers pass secret values
    separately if they build their own messages.
    """
    sleep = sleep or time.sleep
    call_kwargs = dict(kwargs or {})
    attempts = max(1, int(attempts))
    last_status: int | None = None
    for attempt in range(attempts):
        try:
            response = http(url, **call_kwargs)
        except Exception as exc:
            if retry_transport and attempt < attempts - 1:
                sleep(backoff_delay(attempt))
                continue
            raise HttpRequestError(
                scrub_secrets(f"{label} failed: {type(exc).__name__}", secrets),
                retryable=retry_transport,
            ) from None
        status = _status(response)
        if status is not None and status >= 400:
            last_status = status
            if status in RETRYABLE_STATUS and attempt < attempts - 1:
                retry_after = _retry_after(response)
                _close_response(response)
                sleep(backoff_delay(attempt, retry_after))
                continue
            _close_response(response)
            raise HttpRequestError(
                scrub_secrets(f"{label} failed: HTTP {status}", secrets),
                status=status,
                retryable=status in RETRYABLE_STATUS,
            )
        try:
            response.raise_for_status()
        except Exception:
            last_status = status
            if status is not None and status in RETRYABLE_STATUS and attempt < attempts - 1:
                retry_after = _retry_after(response)
                _close_response(response)
                sleep(backoff_delay(attempt, retry_after))
                continue
            _close_response(response)
            raise HttpRequestError(
                scrub_secrets(
                    f"{label} failed: HTTP {status if status is not None else 'error'}", secrets
                ),
                status=status,
                retryable=status in RETRYABLE_STATUS if status is not None else False,
            ) from None
        return response
    raise HttpRequestError(
        scrub_secrets(
            f"{label} failed after {attempts} attempts: HTTP {last_status}", secrets
        ),
        status=last_status,
        retryable=True,
    )


def clean_text(value, limit: int | None = None) -> str | None:
    """Strip ANSI escapes and control characters, collapse whitespace, and bound the length."""
    if not isinstance(value, str):
        return None
    text = ANSI_RE.sub("", value)
    text = CONTROL_RE.sub("", text).strip()
    text = " ".join(text.split())
    if limit is not None:
        text = text[:limit]
    return text or None


def clean_url(value, limit: int = MAX_URL_LENGTH) -> str | None:
    """Return a safe http or https URL with no control characters, or None."""
    if not isinstance(value, str):
        return None
    raw = ANSI_RE.sub("", value)
    raw = CONTROL_RE.sub("", raw).strip()
    if not raw or len(raw) > limit:
        return None
    if any(ch.isspace() for ch in raw):
        return None
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    if not parsed.netloc:
        return None
    return raw


def _is_sensitive_env_name(name: str) -> bool:
    upper = name.upper()
    return upper in SENSITIVE_ENV_VARS or upper.endswith(SENSITIVE_ENV_SUFFIXES)


def sensitive_values() -> list[str]:
    values = []
    for name, value in os.environ.items():
        if not value or len(value) < 4:
            continue
        if _is_sensitive_env_name(name):
            values.append(value)
    return values


def scrub_secrets(text, secrets=()) -> str:
    """Remove known secret values and secret-like query parameters from error text."""
    try:
        out = str(text)
    except Exception:
        return ""
    out = ANSI_RE.sub("", out)
    out = CONTROL_RE.sub("", out)
    for secret in list(secrets) + sensitive_values():
        if secret and len(str(secret)) >= 3:
            out = out.replace(str(secret), "REDACTED")
    out = SECRET_PARAM_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}REDACTED", out)
    return out


def clean_child_env(extra_remove=()) -> dict[str, str]:
    """Return a copy of the environment without the tool's own data-source key variables."""
    remove = {str(name).upper() for name in extra_remove}
    env = {}
    for name, value in os.environ.items():
        upper = name.upper()
        if upper in SENSITIVE_ENV_VARS or upper in remove:
            continue
        env[name] = value
    return env


def kill_process_tree(process) -> None:
    """Kill a subprocess group on POSIX or a process tree on Windows. Guard against an exited process."""
    if process is None:
        return
    try:
        if process.poll() is not None:
            return
    except (OSError, ProcessLookupError):
        pass
    if os.name == "posix":
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    elif os.name == "nt":
        system_root = os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"
        candidate = os.path.join(system_root, "System32", "taskkill.exe")
        taskkill = candidate if os.path.exists(candidate) else "taskkill"
        try:
            subprocess.run(
                [taskkill, "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        if process.poll() is None:
            process.kill()
    except (ProcessLookupError, OSError):
        pass
