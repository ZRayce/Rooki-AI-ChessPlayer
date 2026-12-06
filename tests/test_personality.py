import unittest

import chess

from rooki.personality import RookiPersonality


class RookiPersonalityTests(unittest.TestCase):
    def test_game_start_returns_a_character_line(self):
        self.assertTrue(RookiPersonality(seed=1).game_start())

    def test_own_move_commentary_includes_san(self):
        board = chess.Board()
        move = chess.Move.from_uci("e2e4")
        line = RookiPersonality(seed=1).own_move(board, move)
        self.assertIn("e4", line)

    def test_capture_commentary_mentions_capture(self):
        board = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
        move = chess.Move.from_uci("e4d5")
        line = RookiPersonality(seed=2).own_move(board, move)
        self.assertIn("capture", line.lower())


if __name__ == "__main__":
    unittest.main()
