"""Local, persistent memory for Rooki's games, lessons, preferences, patterns, and moments."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Iterator

from .config import DB_PATH

_SENSITIVE_ATTR_RE = re.compile(
    r"(?i)("
    r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"  # email
    r"|\b(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4})\b"  # phone
    r"|\b\d{3}-\d{2}-\d{4}\b"  # SSN
    r"|\b(?:home\s+address|street\s+address|ip\s+address|social\s+security|credit\s+card|passport)\b"
    r"|\b(?:diagnosis|medical\s+condition|prescription|medication|mental\s+health|depression|therapy)\b"
    r"|\b(?:political\s+party|voted\s+for|religion|religious\s+belief|sexual\s+orientation|race|ethnicity)\b"
    r")"
)

_PROMPT_INJECT_NAME_RE = re.compile(
    r"(?i)(ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|system\s*:|assistant\s*:)"
)


def make_viewer_id(platform: str, raw_viewer_id: str) -> str:
    """Build a stable platform-scoped viewer primary key (never keyed by mutable display name alone)."""
    plat = re.sub(r"[^a-z0-9_-]+", "", (platform or "local").strip().lower()) or "local"
    uid = str(raw_viewer_id or "").strip()
    if not uid:
        raise ValueError("raw_viewer_id must be non-empty")
    return f"{plat}:{uid[:120]}"


def sanitize_viewer_display_name(name: str) -> str:
    cleaned = " ".join(str(name or "viewer").split()).strip()
    cleaned = _PROMPT_INJECT_NAME_RE.sub("", cleaned).strip()
    cleaned = re.sub(r"[\r\n\t\x00-\x1f]", "", cleaned)
    return (cleaned[:40] or "viewer")


def contains_sensitive_viewer_data(text: str) -> bool:
    return bool(_SENSITIVE_ATTR_RE.search(text or ""))


ACHIEVEMENTS_CATALOG: dict[str, tuple[str, str]] = {
    "first_game": ("🎮 First Match", "Completed your first game with Rooki!"),
    "first_win": ("🏆 Rooki Challenger", "Won your first chess match!"),
    "win_streak_3": ("🔥 Hat-Trick Streak", "Reached a 3-game win streak!"),
    "first_puzzle": ("🧩 Tactician's Spark", "Solved your first tactical chess puzzle!"),
    "puzzle_streak_3": ("⚡ Puzzle Rush x3", "Solved 3 puzzles in a row with zero mistakes!"),
    "castle_master": ("🏰 Castle Royalty", "Castled to keep your king safe!"),
    "fork_wizard": ("🍴 Fork Wizard", "Delivered a tactical double-attack fork!"),
    "checkmate_royalty": ("👑 Checkmate Crown", "Delivered a decisive checkmate!"),
    "level_5": ("⭐ Training Arc Lv.5", "Leveled up Rooki's training arc to Level 5!"),
}


def xp_to_level(xp: int) -> tuple[int, int, int]:
    """Return `(level, xp_into_current_level, xp_required_for_next_level)`."""
    remaining = max(0, int(xp))
    level = 1
    while True:
        needed = 100 + (level - 1) * 40
        if remaining < needed:
            return level, remaining, needed
        remaining -= needed
        level += 1


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RookiMemory:
    """Small SQLite notebook. All memory remains local and user-controllable."""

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
            # Additive v2.0 tables: user-approved preferences & recurring mistake patterns
            con.execute("""CREATE TABLE IF NOT EXISTS preferences (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL)""")
            con.execute("""CREATE TABLE IF NOT EXISTS learning_patterns (
                theme TEXT PRIMARY KEY,
                count INTEGER NOT NULL DEFAULT 1,
                last_seen TEXT NOT NULL,
                sample_note TEXT NOT NULL DEFAULT '')""")
            con.execute("""CREATE TABLE IF NOT EXISTS achievements (
                code TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                unlocked_at TEXT NOT NULL)""")
            # Additive v2.4 tables: minimal, platform-scoped, opt-outable viewer memory
            con.execute("""CREATE TABLE IF NOT EXISTS viewer_profiles (
                viewer_id TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                display_name TEXT,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                times_seen INTEGER NOT NULL DEFAULT 0,
                opted_out INTEGER NOT NULL DEFAULT 0,
                memory_summary TEXT,
                favorite_opening TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL)""")
            con.execute("""CREATE TABLE IF NOT EXISTS viewer_interactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                viewer_id TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                interaction_type TEXT NOT NULL,
                short_summary TEXT NOT NULL,
                game_id TEXT,
                FOREIGN KEY(viewer_id) REFERENCES viewer_profiles(viewer_id) ON DELETE CASCADE)""")
            con.execute("""CREATE TABLE IF NOT EXISTS viewer_rivalries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                viewer_id TEXT NOT NULL,
                opponent_label TEXT NOT NULL,
                wins INTEGER NOT NULL DEFAULT 0,
                losses INTEGER NOT NULL DEFAULT 0,
                draws INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                UNIQUE(viewer_id, opponent_label),
                FOREIGN KEY(viewer_id) REFERENCES viewer_profiles(viewer_id) ON DELETE CASCADE)""")
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_viewer_profiles_platform "
                "ON viewer_profiles(platform, last_seen_at)"
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_viewer_interactions_viewer_time "
                "ON viewer_interactions(viewer_id, occurred_at)"
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_viewer_rivalries_viewer "
                "ON viewer_rivalries(viewer_id)"
            )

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
                (_now(), result, pgn, plies),
            )
            return int(cur.lastrowid)

    def list_games(self, *, limit: int = 20) -> list[dict[str, Any]]:
        limit = max(1, min(100, int(limit)))
        with self._connect() as con:
            rows = con.execute(
                "SELECT id, played_at, result, plies, pgn FROM games ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            dict(zip(("id", "played_at", "result", "plies", "pgn"), row))
            for row in rows
        ]

    def delete_game(self, game_id: int) -> bool:
        with self._connect() as con:
            con.execute("DELETE FROM lessons WHERE source_game_id=?", (int(game_id),))
            cur = con.execute("DELETE FROM games WHERE id=?", (int(game_id),))
            return cur.rowcount > 0

    def add_lesson(self, lesson: str, source_game_id: int | None = None):
        lesson = str(lesson).strip()
        if not lesson:
            return
        with self._connect() as con:
            con.execute(
                "INSERT INTO lessons (created_at,lesson,source_game_id) VALUES (?,?,?)",
                (_now(), lesson[:2000], source_game_id),
            )

    def stats(self):
        with self._connect() as con:
            games, plies = con.execute(
                "SELECT COUNT(*),COALESCE(SUM(plies),0) FROM games"
            ).fetchone()
            lessons = con.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
        return {"games": games, "plies": plies, "lessons": lessons}

    def get_profile(self, key: str, default: float = 1.0) -> float:
        with self._connect() as con:
            row = con.execute("SELECT value FROM profile WHERE key=?", (key,)).fetchone()
        return float(row[0]) if row else float(default)

    def adjust_profile(
        self, key: str, delta: float, minimum: float = 0.5,
        maximum: float = 1.5, default: float = 1.0,
    ) -> float:
        if not key or len(key) > 80:
            raise ValueError("Profile key must contain 1-80 characters.")
        with self._connect() as con:
            row = con.execute("SELECT value FROM profile WHERE key=?", (key,)).fetchone()
            current = float(row[0]) if row else float(default)
            updated = max(minimum, min(maximum, current + delta))
            con.execute(
                "INSERT INTO profile (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, updated),
            )
        return updated

    def set_preference(self, key: str, value: str) -> None:
        clean_key = str(key).strip()
        if not clean_key or len(clean_key) > 80:
            raise ValueError("Preference key must contain 1-80 characters.")
        with self._connect() as con:
            con.execute(
                "INSERT INTO preferences (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (clean_key, str(value)[:500], _now()),
            )

    def get_preference(self, key: str, default: str = "") -> str:
        with self._connect() as con:
            row = con.execute("SELECT value FROM preferences WHERE key=?", (key,)).fetchone()
        return str(row[0]) if row else default

    def all_preferences(self) -> dict[str, str]:
        with self._connect() as con:
            rows = con.execute("SELECT key, value FROM preferences ORDER BY key").fetchall()
        return {str(k): str(v) for k, v in rows}

    def delete_preference(self, key: str) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM preferences WHERE key=?", (key,))
            return cur.rowcount > 0

    def record_pattern(self, theme: str, sample_note: str = "") -> int:
        clean_theme = str(theme).strip().casefold()[:60]
        if not clean_theme:
            raise ValueError("Pattern theme must be non-empty.")
        with self._connect() as con:
            con.execute(
                """INSERT INTO learning_patterns (theme, count, last_seen, sample_note)
                   VALUES (?, 1, ?, ?)
                   ON CONFLICT(theme) DO UPDATE SET
                   count=learning_patterns.count + 1,
                   last_seen=excluded.last_seen,
                   sample_note=CASE WHEN excluded.sample_note != '' THEN excluded.sample_note ELSE learning_patterns.sample_note END""",
                (clean_theme, _now(), str(sample_note)[:400]),
            )
            row = con.execute(
                "SELECT count FROM learning_patterns WHERE theme=?", (clean_theme,)
            ).fetchone()
            return int(row[0])

    def recurring_patterns(self, *, limit: int = 10) -> list[dict[str, Any]]:
        limit = max(1, min(50, int(limit)))
        with self._connect() as con:
            rows = con.execute(
                "SELECT theme, count, last_seen, sample_note FROM learning_patterns "
                "ORDER BY count DESC, last_seen DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            dict(zip(("theme", "count", "last_seen", "sample_note"), row))
            for row in rows
        ]

    def training_focus(self) -> str:
        patterns = self.recurring_patterns(limit=3)
        if not patterns:
            return "Play a few games and run post-game review to discover training focus areas."
        top = patterns[0]
        readable = top["theme"].replace("_", " ")
        return f"Top recurring focus: {readable} ({top['count']} occurrences). {top['sample_note']}".strip()

    def remember(
        self, content: str, *, category: str = "general",
        importance: float = 0.5, confidence: float = 1.0,
    ) -> int:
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
            con.execute(
                """INSERT INTO memories
                (category,content,importance,confidence,created_at,updated_at)
                VALUES (?,?,?,?,?,?)
                ON CONFLICT(category,content) DO UPDATE SET
                importance=MAX(memories.importance,excluded.importance),
                confidence=excluded.confidence, updated_at=excluded.updated_at""",
                (category, content, importance, confidence, now, now),
            )
            row = con.execute(
                "SELECT id FROM memories WHERE category=? AND content=?",
                (category, content),
            ).fetchone()
            return int(row[0])

    def recall(
        self, query: str | None = None, *, category: str | None = None,
        limit: int = 10,
    ) -> list[dict]:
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
                "FROM memories" + where
                + " ORDER BY importance DESC, access_count DESC, updated_at DESC LIMIT ?",
                (*args, limit),
            ).fetchall()
            if rows:
                con.executemany(
                    "UPDATE memories SET access_count=access_count+1 WHERE id=?",
                    [(row[0],) for row in rows],
                )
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
            cur = con.execute(
                "INSERT INTO moments (created_at,kind,detail) VALUES (?,?,?)",
                (_now(), kind, detail),
            )
            return int(cur.lastrowid)

    def recent_moments(self, *, limit: int = 10) -> list[dict]:
        limit = max(1, min(50, int(limit)))
        with self._connect() as con:
            rows = con.execute(
                "SELECT id,created_at,kind,detail FROM moments ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(zip(("id", "created_at", "kind", "detail"), row)) for row in rows]

    def unlock_achievement(self, code: str) -> str | None:
        """Unlock an achievement once; returns its display title if newly unlocked."""
        entry = ACHIEVEMENTS_CATALOG.get(code)
        if entry is None:
            return None
        title, desc = entry
        with self._connect() as con:
            cur = con.execute(
                "INSERT OR IGNORE INTO achievements (code, title, description, unlocked_at) VALUES (?,?,?,?)",
                (code, title, desc, _now()),
            )
            if cur.rowcount > 0:
                return title
        return None

    def list_achievements(self) -> list[dict[str, str]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT code, title, description, unlocked_at FROM achievements ORDER BY unlocked_at DESC"
            ).fetchall()
        return [dict(zip(("code", "title", "description", "unlocked_at"), r)) for r in rows]

    def award_xp(self, amount: int, *, reason: str = "") -> dict[str, Any]:
        """Award training-arc XP and return updated level & any newly unlocked badges."""
        gain = max(0, int(amount))
        prev_xp = int(self.get_profile("xp", 0.0))
        prev_lvl, _, _ = xp_to_level(prev_xp)
        new_xp = prev_xp + gain
        with self._connect() as con:
            con.execute(
                "INSERT INTO profile (key, value) VALUES ('xp', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (float(new_xp),),
            )
        new_lvl, into_lvl, needed = xp_to_level(new_xp)
        unlocked: list[str] = []
        if new_lvl >= 5:
            badge = self.unlock_achievement("level_5")
            if badge:
                unlocked.append(badge)
        if reason:
            self.record_moment("xp", f"+{gain} XP ({reason})")
        return {
            "xp": new_xp,
            "gained": gain,
            "level": new_lvl,
            "leveled_up": new_lvl > prev_lvl,
            "xp_in_level": into_lvl,
            "xp_for_next": needed,
            "unlocked": unlocked,
        }

    def record_puzzle_solved(self, *, streak: int = 1) -> dict[str, Any]:
        solved = int(self.get_profile("puzzles_solved", 0.0)) + 1
        with self._connect() as con:
            con.execute(
                "INSERT INTO profile (key, value) VALUES ('puzzles_solved', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (float(solved),),
            )
        xp_gain = 25 + min(25, max(0, streak - 1) * 5)
        res = self.award_xp(xp_gain, reason=f"solved puzzle #{solved}")
        for code, cond in (("first_puzzle", solved >= 1), ("puzzle_streak_3", streak >= 3)):
            if cond:
                b = self.unlock_achievement(code)
                if b:
                    res["unlocked"].append(b)
        res["puzzles_solved"] = solved
        return res

    def record_game_outcome(self, *, won: bool, drew: bool = False) -> dict[str, Any]:
        wins = int(self.get_profile("wins", 0.0))
        streak = int(self.get_profile("win_streak", 0.0))
        best = int(self.get_profile("best_streak", 0.0))
        if won:
            wins += 1
            streak += 1
            best = max(best, streak)
            xp_gain = 60
            reason = "game victory"
        elif drew:
            streak = 0
            xp_gain = 35
            reason = "game draw"
        else:
            streak = 0
            xp_gain = 25
            reason = "training arc lesson (loss)"
        with self._connect() as con:
            for k, v in (("wins", wins), ("win_streak", streak), ("best_streak", best)):
                con.execute(
                    "INSERT INTO profile (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (k, float(v)),
                )
        res = self.award_xp(xp_gain, reason=reason)
        for code, cond in (
            ("first_game", True),
            ("first_win", won),
            ("win_streak_3", streak >= 3),
        ):
            if cond:
                b = self.unlock_achievement(code)
                if b:
                    res["unlocked"].append(b)
        res["wins"] = wins
        res["win_streak"] = streak
        res["best_streak"] = best
        return res

    def progression_summary(self) -> dict[str, Any]:
        xp = int(self.get_profile("xp", 0.0))
        level, into_lvl, needed = xp_to_level(xp)
        return {
            "xp": xp,
            "level": level,
            "xp_in_level": into_lvl,
            "xp_for_next": needed,
            "wins": int(self.get_profile("wins", 0.0)),
            "win_streak": int(self.get_profile("win_streak", 0.0)),
            "best_streak": int(self.get_profile("best_streak", 0.0)),
            "puzzles_solved": int(self.get_profile("puzzles_solved", 0.0)),
            "achievements": self.list_achievements(),
        }

    def export_snapshot(self, output_path: str | Path) -> Path:
        """Export all local memory records transparently to a user-owned JSON file."""
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "exported_at": _now(),
            "stats": self.stats(),
            "progression": self.progression_summary(),
            "preferences": self.all_preferences(),
            "memories": self.recall(limit=50),
            "patterns": self.recurring_patterns(limit=50),
            "games": self.list_games(limit=100),
            "recent_moments": self.recent_moments(limit=50),
        }
        target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return target

    def clear_all(self) -> None:
        """Delete all stored memory records while preserving schema."""
        with self._connect() as con:
            for table in (
                "lessons", "games", "memories", "moments",
                "preferences", "learning_patterns", "achievements",
                "viewer_interactions", "viewer_rivalries", "viewer_profiles",
            ):
                con.execute(f"DELETE FROM {table}")
            con.execute("DELETE FROM profile WHERE key != 'risk_tolerance'")
            con.execute("UPDATE profile SET value=1.0 WHERE key='risk_tolerance'")

    # ── v2.4 Platform-Scoped Per-Viewer Memory (local, minimal, opt-outable, deletable) ──

    def get_viewer_profile(self, platform: str, raw_viewer_id: str) -> dict[str, Any] | None:
        vid = make_viewer_id(platform, raw_viewer_id)
        with self._connect() as con:
            row = con.execute(
                "SELECT viewer_id, platform, display_name, first_seen_at, last_seen_at, "
                "times_seen, opted_out, memory_summary, favorite_opening, created_at, updated_at "
                "FROM viewer_profiles WHERE viewer_id=?",
                (vid,),
            ).fetchone()
        if not row:
            return None
        return dict(
            zip(
                (
                    "viewer_id", "platform", "display_name", "first_seen_at", "last_seen_at",
                    "times_seen", "opted_out", "memory_summary", "favorite_opening",
                    "created_at", "updated_at",
                ),
                row,
            )
        )

    def record_viewer_seen(
        self,
        platform: str,
        raw_viewer_id: str,
        display_name: str,
        *,
        now_iso: str | None = None,
    ) -> dict[str, Any]:
        """Record a platform-scoped viewer sighting; immediately respects opt-out."""
        vid = make_viewer_id(platform, raw_viewer_id)
        plat = vid.split(":", 1)[0]
        clean_name = sanitize_viewer_display_name(display_name)
        ts = now_iso or _now()
        with self._connect() as con:
            row = con.execute(
                "SELECT opted_out, times_seen FROM viewer_profiles WHERE viewer_id=?",
                (vid,),
            ).fetchone()
            if row is not None:
                if int(row[0]) == 1:
                    # Opted-out viewer: do not update visit counts or write profile data
                    pass
                else:
                    con.execute(
                        "UPDATE viewer_profiles SET display_name=?, last_seen_at=?, "
                        "times_seen=times_seen+1, updated_at=? WHERE viewer_id=?",
                        (clean_name, ts, ts, vid),
                    )
            else:
                con.execute(
                    "INSERT INTO viewer_profiles "
                    "(viewer_id, platform, display_name, first_seen_at, last_seen_at, "
                    "times_seen, opted_out, memory_summary, favorite_opening, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, 1, 0, NULL, NULL, ?, ?)",
                    (vid, plat, clean_name, ts, ts, ts, ts),
                )
        return self.get_viewer_profile(platform, raw_viewer_id) or {"viewer_id": vid, "opted_out": 1}

    def set_viewer_opt_out(
        self,
        platform: str,
        raw_viewer_id: str,
        display_name: str = "viewer",
        *,
        opted_out: bool,
    ) -> dict[str, Any]:
        """Immediately opt a viewer out (clearing memory fields) or back in."""
        vid = make_viewer_id(platform, raw_viewer_id)
        plat = vid.split(":", 1)[0]
        clean_name = sanitize_viewer_display_name(display_name)
        ts = _now()
        flag = 1 if opted_out else 0
        with self._connect() as con:
            exists = con.execute(
                "SELECT 1 FROM viewer_profiles WHERE viewer_id=?", (vid,)
            ).fetchone()
            if exists:
                if opted_out:
                    con.execute(
                        "UPDATE viewer_profiles SET opted_out=1, memory_summary=NULL, "
                        "favorite_opening=NULL, updated_at=? WHERE viewer_id=?",
                        (ts, vid),
                    )
                    con.execute("DELETE FROM viewer_interactions WHERE viewer_id=?", (vid,))
                else:
                    con.execute(
                        "UPDATE viewer_profiles SET opted_out=0, display_name=?, updated_at=? "
                        "WHERE viewer_id=?",
                        (clean_name, ts, vid),
                    )
            else:
                con.execute(
                    "INSERT INTO viewer_profiles "
                    "(viewer_id, platform, display_name, first_seen_at, last_seen_at, "
                    "times_seen, opted_out, memory_summary, favorite_opening, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, 0, ?, NULL, NULL, ?, ?)",
                    (vid, plat, clean_name, ts, ts, flag, ts, ts),
                )
        return self.get_viewer_profile(platform, raw_viewer_id) or {"viewer_id": vid, "opted_out": flag}

    def forget_viewer(self, platform: str, raw_viewer_id: str) -> bool:
        """Delete a viewer's profile and cascade-delete all interactions and rivalries."""
        vid = make_viewer_id(platform, raw_viewer_id)
        with self._connect() as con:
            con.execute("DELETE FROM viewer_interactions WHERE viewer_id=?", (vid,))
            con.execute("DELETE FROM viewer_rivalries WHERE viewer_id=?", (vid,))
            cur = con.execute("DELETE FROM viewer_profiles WHERE viewer_id=?", (vid,))
            return cur.rowcount > 0

    def delete_viewer_by_id(self, viewer_id: str) -> bool:
        """Creator-facing deletion by full platform-scoped viewer_id."""
        vid = str(viewer_id or "").strip()
        if not vid:
            return False
        with self._connect() as con:
            con.execute("DELETE FROM viewer_interactions WHERE viewer_id=?", (vid,))
            con.execute("DELETE FROM viewer_rivalries WHERE viewer_id=?", (vid,))
            cur = con.execute("DELETE FROM viewer_profiles WHERE viewer_id=?", (vid,))
            return cur.rowcount > 0

    def update_viewer_memory(
        self,
        platform: str,
        raw_viewer_id: str,
        *,
        summary: str | None = None,
        favorite_opening: str | None = None,
        max_summary_chars: int = 500,
    ) -> bool:
        """Update short approved summary/opening; rejects opted-out viewers and sensitive data."""
        vid = make_viewer_id(platform, raw_viewer_id)
        cap = max(40, min(1000, int(max_summary_chars)))
        if summary is not None and contains_sensitive_viewer_data(summary):
            return False
        if favorite_opening is not None and contains_sensitive_viewer_data(favorite_opening):
            return False
        ts = _now()
        with self._connect() as con:
            row = con.execute(
                "SELECT opted_out FROM viewer_profiles WHERE viewer_id=?", (vid,)
            ).fetchone()
            if not row or int(row[0]) == 1:
                return False
            if summary is not None:
                clean_sum = " ".join(str(summary).split()).strip()[:cap]
                clean_sum = _PROMPT_INJECT_NAME_RE.sub("", clean_sum).strip()
                con.execute(
                    "UPDATE viewer_profiles SET memory_summary=?, updated_at=? WHERE viewer_id=?",
                    (clean_sum or None, ts, vid),
                )
            if favorite_opening is not None:
                clean_open = " ".join(str(favorite_opening).split()).strip()[:80]
                con.execute(
                    "UPDATE viewer_profiles SET favorite_opening=?, updated_at=? WHERE viewer_id=?",
                    (clean_open or None, ts, vid),
                )
        return True

    def record_viewer_interaction(
        self,
        platform: str,
        raw_viewer_id: str,
        interaction_type: str,
        short_summary: str,
        *,
        game_id: str | None = None,
    ) -> bool:
        """Store a concise verified interaction summary (never raw chat logs or sensitive PII)."""
        vid = make_viewer_id(platform, raw_viewer_id)
        clean_sum = " ".join(str(short_summary or "").split()).strip()[:200]
        if not clean_sum or contains_sensitive_viewer_data(clean_sum):
            return False
        with self._connect() as con:
            row = con.execute(
                "SELECT opted_out FROM viewer_profiles WHERE viewer_id=?", (vid,)
            ).fetchone()
            if not row or int(row[0]) == 1:
                return False
            con.execute(
                "INSERT INTO viewer_interactions (viewer_id, occurred_at, interaction_type, short_summary, game_id) "
                "VALUES (?, ?, ?, ?, ?)",
                (vid, _now(), str(interaction_type)[:40], clean_sum, (str(game_id)[:40] if game_id else None)),
            )
        return True

    def list_viewer_interactions(self, platform: str, raw_viewer_id: str, *, limit: int = 10) -> list[dict[str, Any]]:
        vid = make_viewer_id(platform, raw_viewer_id)
        with self._connect() as con:
            rows = con.execute(
                "SELECT id, viewer_id, occurred_at, interaction_type, short_summary, game_id "
                "FROM viewer_interactions WHERE viewer_id=? ORDER BY id DESC LIMIT ?",
                (vid, max(1, min(50, int(limit)))),
            ).fetchall()
        return [
            dict(zip(("id", "viewer_id", "occurred_at", "interaction_type", "short_summary", "game_id"), r))
            for r in rows
        ]

    def record_viewer_rivalry(
        self,
        platform: str,
        raw_viewer_id: str,
        opponent_label: str,
        outcome: str,
    ) -> bool:
        """Record a verified game result (`win`, `loss`, or `draw`) for a viewer rivalry."""
        vid = make_viewer_id(platform, raw_viewer_id)
        norm_out = str(outcome or "").strip().lower()
        if norm_out not in {"win", "loss", "draw"}:
            raise ValueError("outcome must be 'win', 'loss', or 'draw'")
        opp = " ".join(str(opponent_label or "Rooki").split()).strip()[:48] or "Rooki"
        ts = _now()
        w = 1 if norm_out == "win" else 0
        l = 1 if norm_out == "loss" else 0
        d = 1 if norm_out == "draw" else 0
        with self._connect() as con:
            row = con.execute(
                "SELECT opted_out FROM viewer_profiles WHERE viewer_id=?", (vid,)
            ).fetchone()
            if not row or int(row[0]) == 1:
                return False
            con.execute(
                "INSERT INTO viewer_rivalries (viewer_id, opponent_label, wins, losses, draws, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(viewer_id, opponent_label) DO UPDATE SET "
                "wins=wins+excluded.wins, losses=losses+excluded.losses, "
                "draws=draws+excluded.draws, updated_at=excluded.updated_at",
                (vid, opp, w, l, d, ts),
            )
        return True

    def list_viewer_rivalries(self, platform: str, raw_viewer_id: str) -> list[dict[str, Any]]:
        vid = make_viewer_id(platform, raw_viewer_id)
        with self._connect() as con:
            rows = con.execute(
                "SELECT opponent_label, wins, losses, draws, updated_at "
                "FROM viewer_rivalries WHERE viewer_id=? ORDER BY updated_at DESC",
                (vid,),
            ).fetchall()
        return [
            dict(zip(("opponent_label", "wins", "losses", "draws", "updated_at"), r))
            for r in rows
        ]

    def safe_viewer_greeting(self, platform: str, raw_viewer_id: str) -> str | None:
        """Return a safe public greeting for a returning non-opted-out viewer, or None."""
        prof = self.get_viewer_profile(platform, raw_viewer_id)
        if not prof or int(prof.get("opted_out", 0)) == 1:
            return None
        if int(prof.get("times_seen", 0)) < 2:
            return None
        name = sanitize_viewer_display_name(prof.get("display_name") or "friend")
        opening = (prof.get("favorite_opening") or "").strip()
        if opening:
            return f"Welcome back, {name}! Ready for another {opening} adventure?"
        summary = (prof.get("memory_summary") or "").strip()
        if summary and not contains_sensitive_viewer_data(summary):
            return f"Welcome back, {name}! {summary[:110]}"
        return f"Welcome back, {name}! Good to see you back by the 64 squares!"

    def list_viewer_profiles(self, *, limit: int = 50) -> list[dict[str, Any]]:
        """Creator-facing inspection list of local viewer profiles."""
        with self._connect() as con:
            rows = con.execute(
                "SELECT viewer_id, platform, display_name, first_seen_at, last_seen_at, "
                "times_seen, opted_out, memory_summary, favorite_opening "
                "FROM viewer_profiles ORDER BY last_seen_at DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
        return [
            dict(
                zip(
                    (
                        "viewer_id", "platform", "display_name", "first_seen_at",
                        "last_seen_at", "times_seen", "opted_out",
                        "memory_summary", "favorite_opening",
                    ),
                    r,
                )
            )
            for r in rows
        ]

    def prune_viewer_profiles(self, *, retention_days: int = 180, now_dt: datetime | None = None) -> int:
        """Remove inactive viewer profiles older than `retention_days` (cascade-deletes children)."""
        days = max(1, int(retention_days))
        ref = now_dt or datetime.now(timezone.utc)
        cutoff = (ref - timedelta(days=days)).isoformat()
        with self._connect() as con:
            cur = con.execute(
                "DELETE FROM viewer_profiles WHERE last_seen_at < ?",
                (cutoff,),
            )
            return int(cur.rowcount)

    def context_summary(self, *, limit: int = 8) -> str:
        """Compact, deterministic context for dialogue/overlay integrations."""
        facts = self.recall(limit=limit)
        stats = self.stats()
        lines = [f"Games played: {stats['games']}; lessons saved: {stats['lessons']}."]
        lines.extend(f"- [{item['category']}] {item['content']}" for item in facts)
        return "\n".join(lines)
