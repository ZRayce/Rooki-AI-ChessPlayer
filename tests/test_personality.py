import tempfile
import unittest
from pathlib import Path

import chess

from rooki.memory import RookiMemory
from rooki.personality import RookiPersonality


class RookiPersonalityTests(unittest.TestCase):
    def test_game_start_returns_creator_style_character_line(self):
        line = RookiPersonality(seed=1).game_start()
        self.assertTrue(line)
        self.assertTrue(any(word in line.lower() for word in ("chat", "board", "game")))

    def test_own_move_commentary_includes_san(self):
        board = chess.Board()
        move = chess.Move.from_uci("e2e4")
        line = RookiPersonality(seed=1).own_move(board, move)
        self.assertIn("e4", line)

    def test_capture_commentary_mentions_capture(self):
        board = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
        move = chess.Move.from_uci("e4d5")
        line = RookiPersonality(seed=2).own_move(board, move)
        self.assertIn("exd5", line.lower())

    def test_personality_persists_moments_in_local_memory(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = RookiMemory(Path(directory) / "memory.sqlite3")
            personality = RookiPersonality(seed=3, memory=memory)
            personality.game_start()
            personality.opponent_move("e5")
            moments = memory.recent_moments(limit=5)
            self.assertEqual([item["kind"] for item in moments],
                             ["opponent_move", "game_start"])

    def test_chat_prompt_invites_viewer_interaction(self):
        self.assertIn("Chat", RookiPersonality(seed=4).chat_prompt())

    def test_capture_and_check_set_distinct_moods(self):
        capture_board = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
        personality = RookiPersonality(seed=5)
        personality.own_move(capture_board, chess.Move.from_uci("e4d5"))
        self.assertEqual(personality.mood, "excited")

        checking_board = chess.Board("4k3/8/8/8/8/8/4Q3/4K3 w - - 0 1")
        personality.own_move(checking_board, chess.Move.from_uci("e2e7"))
        self.assertEqual(personality.mood, "dramatic")

    def test_game_end_and_special_reactions_set_mood(self):
        personality = RookiPersonality(seed=6)
        personality.game_end("mate")
        self.assertEqual(personality.mood, "heartbreak")
        personality.victory_reaction()
        self.assertEqual(personality.mood, "victory")
        personality.blunder_reaction("dropped a rook")
        self.assertEqual(personality.mood, "heartbreak")


if __name__ == "__main__":
    unittest.main()
