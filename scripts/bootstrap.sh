#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

PYTHON=${PYTHON:-python3}
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "error: $PYTHON was not found. Install Python 3.11 or later." >&2
    exit 1
fi

VENV="$ROOT/.venv"
if [ ! -x "$VENV/bin/python" ]; then
    if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
        echo "error: Python 3.11 or later is required." >&2
        exit 1
    fi
    echo "creating $VENV"
    "$PYTHON" -m venv "$VENV"
fi

PY="$VENV/bin/python"
if ! "$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
    echo "error: Python 3.11 or later is required." >&2
    exit 1
fi

"$PY" -m pip install --disable-pip-version-check --require-hashes -r requirements.txt
"$PY" -m pip install --disable-pip-version-check --no-deps -e .

echo "bootstrap complete"
echo "activate: . .venv/bin/activate"
echo "next: copy .env.example to .env and fill your API keys"
