"""Atomic file write helpers with sibling temporary files."""
from __future__ import annotations

import os
import threading
from pathlib import Path


def _temp_path(path: Path) -> Path:
    return path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")


def _finish(temp: Path, path: Path) -> None:
    try:
        temp.replace(path)
    except BaseException:
        try:
            temp.unlink()
        except OSError:
            pass
        raise


def atomic_write_text(path: str | Path, text: str, encoding: str = "utf-8") -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = _temp_path(target)
    try:
        with temp.open("w", encoding=encoding, newline="") as handle:
            handle.write(text)
    except BaseException:
        try:
            temp.unlink()
        except OSError:
            pass
        raise
    _finish(temp, target)


def atomic_write_bytes(path: str | Path, data: bytes) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = _temp_path(target)
    try:
        with temp.open("wb") as handle:
            handle.write(data)
    except BaseException:
        try:
            temp.unlink()
        except OSError:
            pass
        raise
    _finish(temp, target)
