import sqlite3
import tempfile
import unittest
from pathlib import Path

from rooki.memory import RookiMemory


class RookiMemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.memory = RookiMemory(Path(self.temp.name) / "rooki.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def test_remember_updates_existing_fact_without_duplicate(self):
        first = self.memory.remember("Likes chaotic openings", category="preference", importance=0.4)
        second = self.memory.remember("Likes chaotic openings", category="preference", importance=0.9)
        self.assertEqual(first, second)
        facts = self.memory.recall(category="preference")
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["importance"], 0.9)

    def test_recall_filters_query_and_sorts_by_importance(self):
        self.memory.remember("Prefers rapid games", category="playstyle", importance=0.3)
        self.memory.remember("Enjoys tactical captures", category="playstyle", importance=0.8)
        self.memory.remember("Uses purple overlay", category="stream", importance=0.6)
        found = self.memory.recall("tactical", category="playstyle")
        self.assertEqual([item["content"] for item in found], ["Enjoys tactical captures"])
        self.assertEqual(self.memory.recall(category="playstyle")[0]["importance"], 0.8)

    def test_forget_and_event_journal(self):
        memory_id = self.memory.remember("Test fact")
        self.assertTrue(self.memory.forget(memory_id))
        self.assertFalse(self.memory.forget(memory_id))
        self.memory.record_moment("game_start", "Chat, we're so back!")
        moments = self.memory.recent_moments()
        self.assertEqual(moments[0]["kind"], "game_start")
        self.assertIn("so back", moments[0]["detail"])

    def test_context_summary_is_compact_and_includes_stats(self):
        self.memory.remember("Likes playful commentary", category="personality")
        summary = self.memory.context_summary()
        self.assertIn("Games played: 0", summary)
        self.assertIn("[personality] Likes playful commentary", summary)

    def test_existing_v08_database_is_migrated_additively(self):
        legacy = Path(self.temp.name) / "legacy.sqlite3"
        con = sqlite3.connect(legacy)
        try:
            con.execute("""CREATE TABLE games (
                id INTEGER PRIMARY KEY AUTOINCREMENT, played_at TEXT NOT NULL,
                result TEXT NOT NULL, pgn TEXT NOT NULL, plies INTEGER NOT NULL)""")
            con.execute("""CREATE TABLE lessons (
                id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
                lesson TEXT NOT NULL, source_game_id INTEGER)""")
            con.execute("CREATE TABLE profile (key TEXT PRIMARY KEY, value REAL NOT NULL)")
            con.execute("INSERT INTO profile VALUES ('risk_tolerance', 0.91)")
            con.commit()
        finally:
            con.close()
        migrated = RookiMemory(legacy)
        self.assertAlmostEqual(migrated.get_profile("risk_tolerance"), 0.91)
        migrated.remember("Legacy database survived")
        self.assertEqual(migrated.recall()[0]["content"], "Legacy database survived")


if __name__ == "__main__":
    unittest.main()
