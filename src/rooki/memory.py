"""Local, persistent memory for Rooki's games, lessons, preferences and moments."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .config import DB_PATH


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RookiMemory:
    """Small SQLite notebook. All memory remains local to the user's machine."""

    def __init__(self, path: Path = DB_PATH):
        self.path = Path(path)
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
            con.execute("INSERT OR IGNORE INTO profile (key, value) VALUES ('risk_tolerance', 1.0)")
            # Additive migrations: existing v0.x notebooks are preserved.
            con.execute("""CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL, content TEXT NOT NULL,
                importance REAL NOT NULL DEFAULT 0.5,
                confidence REAL NOT NULL DEFAULT 1.0,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                access_count INTEGER NOT NULL DEFAULT 0,
                UNIQUE(category, content))""")
            con.execute("""CREATE TABLE IF NOT EXISTS moments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL, kind TEXT NOT NULL,
                detail TEXT NOT NULL)""")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Close every connection, including on Windows where open handles lock DBs."""
        con = sqlite3.connect(self.path, timeout=10.0)
        try:
            con.execute("PRAGMA foreign_keys = ON")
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
                (_now(), result, pgn, plies))
            return int(cur.lastrowid)

    def add_lesson(self, lesson: str, source_game_id: int | None = None):
        lesson = str(lesson).strip()
        if not lesson:
            return
        with self._connect() as con:
            con.execute("INSERT INTO lessons (created_at,lesson,source_game_id) VALUES (?,?,?)",
                (_now(), lesson[:2000], source_game_id))

    def stats(self):
        with self._connect() as con:
            games, plies = con.execute(
                "SELECT COUNT(*),COALESCE(SUM(plies),0) FROM games").fetchone()
            lessons = con.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
            memories = con.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            moments = con.execute("SELECT COUNT(*) FROM moments").fetchone()[0]
        return {"games": games, "plies": plies, "lessons": lessons,
                "memories": memories, "moments": moments}

    def get_profile(self, key: str, default: float = 1.0) -> float:
        with self._connect() as con:
            row = con.execute("SELECT value FROM profile WHERE key=?", (key,)).fetchone()
        return float(row[0]) if row else float(default)

    def adjust_profile(self, key: str, delta: float, minimum: float = 0.5,
                       maximum: float = 1.5, default: float = 1.0) -> float:
        if not key or len(key) > 80:
            raise ValueError("Profile key must contain 1-80 characters.")
        with self._connect() as con:
            row = con.execute("SELECT value FROM profile WHERE key=?", (key,)).fetchone()
            current = float(row[0]) if row else float(default)
            updated = max(minimum, min(maximum, current + delta))
            con.execute(
                "INSERT INTO profile (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, updated))
        return updated

    def remember(self, content: str, *, category: str = "general",
                 importance: float = 0.5, confidence: float = 1.0) -> int:
        """Store or refresh a concise fact/preference; returns its stable row ID."""
        content, category = str(content).strip(), str(category).strip().casefold()
        if not content or len(content) > 1000:
            raise ValueError("Memory content must contain 1-1000 characters.")
        if not category or len(category) > 40:
            raise ValueError("Memory category must contain 1-40 characters.")
        importance = max(0.0, min(1.0, float(importance)))
        confidence = max(0.0, min(1.0, float(confidence)))
        now = _now()
        with self._connect() as con:
            con.execute("""INSERT INTO memories
                (category,content,importance,confidence,created_at,updated_at)
                VALUES (?,?,?,?,?,?)
                ON CONFLICT(category,content) DO UPDATE SET
                importance=MAX(memories.importance,excluded.importance),
                confidence=excluded.confidence, updated_at=excluded.updated_at""",
                (category, content, importance, confidence, now, now))
            row = con.execute("SELECT id FROM memories WHERE category=? AND content=?",
                              (category, content)).fetchone()
            return int(row[0])

    def recall(self, query: str | None = None, *, category: str | None = None,
               limit: int = 10) -> list[dict]:
        """Recall relevant memories, prioritizing importance and recent access."""
        limit = max(1, min(50, int(limit)))
        clauses, args = [], []
        if category:
            clauses.append("category=?")
            args.append(category.casefold())
        if query and query.strip():
            clauses.append("content LIKE ? ESCAPE '\\'")
            escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            args.append(f"%{escaped}%")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self._connect() as con:
            rows = con.execute(
                "SELECT id,category,content,importance,confidence,created_at,updated_at "
                "FROM memories" + where +
                " ORDER BY importance DESC, updated_at DESC LIMIT ?", (*args, limit)
            ).fetchall()
            if rows:
                con.executemany("UPDATE memories SET access_count=access_count+1 WHERE id=?",
                                [(row[0],) for row in rows])
        keys = ("id", "category", "content", "importance", "confidence", "created_at", "updated_at")
        return [dict(zip(keys, row)) for row in rows]

    def forget(self, memory_id: int) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM memories WHERE id=?", (int(memory_id),))
            return cur.rowcount > 0

    def record_moment(self, kind: str, detail: str) -> int:
        kind, detail = str(kind).strip()[:40], str(detail).strip()[:1000]
        if not kind or not detail:
            return 0
        with self._connect() as con:
            cur = con.execute("INSERT INTO moments (created_at,kind,detail) VALUES (?,?,?)",
                              (_now(), kind, detail))
            return int(cur.lastrowid)

    def recent_moments(self, *, limit: int = 10) -> list[dict]:
        limit = max(1, min(50, int(limit)))
        with self._connect() as con:
            rows = con.execute(
                "SELECT id,created_at,kind,detail FROM moments ORDER BY id DESC LIMIT ?",
                (limit,)).fetchall()
        return [dict(zip(("id", "created_at", "kind", "detail"), row)) for row in rows]

    def context_summary(self, *, limit: int = 8) -> str:
        """Compact, deterministic context for dialogue/overlay integrations."""
        facts = self.recall(limit=limit)
        stats = self.stats()
        lines = [f"Games played: {stats['games']}; lessons saved: {stats['lessons']}."]
        lines.extend(f"- [{item['category']}] {item['content']}" for item in facts)
        return "\n".join(lines)
