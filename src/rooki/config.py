"""Runtime configuration."""
import os
from pathlib import Path

DATA_DIR = Path("data")
DB_PATH = DATA_DIR / "rooki_memory.sqlite3"
PGN_DIR = DATA_DIR / "games"
STOCKFISH_PATH = os.getenv("STOCKFISH_PATH", "").strip()
REVIEW_DEPTH = int(os.getenv("ROOKI_REVIEW_DEPTH", "12"))
