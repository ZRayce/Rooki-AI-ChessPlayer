"""Runtime configuration and safe local environment loading."""
from __future__ import annotations

import os
from pathlib import Path
import re

_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def load_env_file(path: str | Path = ".env", *, override: bool = False) -> list[str]:
    """Load KEY=VALUE settings without executing shell syntax.

    Existing process variables win by default. Missing files are optional.
    """
    env_path = Path(path).expanduser()
    try:
        lines = env_path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return []

    loaded: list[str] = []
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue

        key, raw_value = line.split("=", 1)
        key = key.strip()
        if not _KEY.fullmatch(key):
            continue
        value = raw_value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].rstrip()

        if not override and key in os.environ:
            continue
        os.environ[key] = value
        loaded.append(key)
    return loaded


# Load before defining constants: review.py and memory.py import these values
# during startup, so loading only inside a CLI main() would be too late.
load_env_file()

DATA_DIR = Path("data")
DB_PATH = DATA_DIR / "rooki_memory.sqlite3"
PGN_DIR = DATA_DIR / "games"
STOCKFISH_PATH = os.getenv("STOCKFISH_PATH", "").strip()
REVIEW_DEPTH = int(os.getenv("ROOKI_REVIEW_DEPTH", "12"))
