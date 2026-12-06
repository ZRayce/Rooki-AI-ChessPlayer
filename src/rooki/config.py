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


# Load before defining constants: imported settings are available at startup.
load_env_file()

DATA_DIR = Path("data")
DB_PATH = DATA_DIR / "rooki_memory.sqlite3"
PGN_DIR = DATA_DIR / "games"
STOCKFISH_PATH = os.getenv("STOCKFISH_PATH", "").strip()
REVIEW_DEPTH = int(os.getenv("ROOKI_REVIEW_DEPTH", "12"))

# LLM calls are deliberately opt-in. Current personality dialogue is deterministic
# and does not call an LLM; this is the conservative baseline for a future chat brain.
LLM_ENABLED = os.getenv("ROOKI_LLM_ENABLED", "false").strip().casefold() in {"1", "true", "yes", "on"}
try:
    LLM_TEMPERATURE = max(0.0, min(1.2, float(os.getenv("ROOKI_LLM_TEMPERATURE", "0.85"))))
except ValueError:
    LLM_TEMPERATURE = 0.85
LLM_MAX_OUTPUT_TOKENS = max(48, min(256, int(os.getenv("ROOKI_LLM_MAX_OUTPUT_TOKENS", "120"))))

TTS_RATE = max(130, min(240, int(os.getenv("ROOKI_TTS_RATE", "188"))))
try:
    TTS_VOLUME = max(0.0, min(1.0, float(os.getenv("ROOKI_TTS_VOLUME", "0.95"))))
except ValueError:
    TTS_VOLUME = 0.95
TTS_VOICE = os.getenv("ROOKI_TTS_VOICE", "").strip()
