"""Persistent game archive and lesson notebook."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .config import DB_PATH


class RookiMemory:
    def __init__(self, path: Path = DB_PATH):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS games (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                played_at TEXT NOT NULL, result TEXT NOT NULL,
                pgn TEXT NOT NULL, plies INTEGER NOT NULL)""")
            con.execute("""CREATE TABLE IF NOT EXISTS lessons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL, lesson TEXT NOT NULL,
                source_game_id INTEGER,
                FOREIGN KEY(source_game_id) REFERENCES games(id))""")
            con.execute("""CREATE TABLE IF NOT EXISTS profile (
                key TEXT PRIMARY KEY, value REAL NOT NULL)""")
            con.execute(
                "INSERT OR IGNORE INTO profile (key, value) VALUES ('risk_tolerance', 1.0)"
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Commit successful work and always close the connection.

        sqlite3.Connection's built-in context manager commits/rolls back but
        does not close the handle. Leaving handles open prevents temporary
        databases from being removed on Windows and can lock the real notebook.
        """
        con = sqlite3.connect(self.path)
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def save_game(self, result: str, pgn: str, plies: int) -> int:
        with self._connect() as con:
            cur = con.execute(
                "INSERT INTO games (played_at,result,pgn,plies) VALUES (?,?,?,?)",
                (datetime.now(timezone.utc).isoformat(), result, pgn, plies))
            return int(cur.lastrowid)

    def add_lesson(self, lesson: str, source_game_id: int | None = None):
        lesson = lesson.strip()
        if not lesson:
            return
        with self._connect() as con:
            con.execute("INSERT INTO lessons (created_at,lesson,source_game_id) VALUES (?,?,?)",
                (datetime.now(timezone.utc).isoformat(), lesson, source_game_id))

    def stats(self):
        with self._connect() as con:
            games, plies = con.execute(
                "SELECT COUNT(*),COALESCE(SUM(plies),0) FROM games").fetchone()
            lessons = con.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
        return {"games": games, "plies": plies, "lessons": lessons}

    def get_profile(self, key: str, default: float = 1.0) -> float:
        with self._connect() as con:
            row = con.execute("SELECT value FROM profile WHERE key=?", (key,)).fetchone()
        return float(row[0]) if row else float(default)

    def adjust_profile(self, key: str, delta: float, minimum: float = 0.5,
                       maximum: float = 1.5, default: float = 1.0) -> float:
        current = self.get_profile(key, default)
        updated = max(minimum, min(maximum, current + delta))
        with self._connect() as con:
            con.execute(
                "INSERT INTO profile (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, updated),
            )
        return updated
