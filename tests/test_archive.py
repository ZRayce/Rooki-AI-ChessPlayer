import tempfile
import unittest
from pathlib import Path

import chess

from rooki.archive import archive_game, lichess_result
from rooki.brain import BeginnerBrain
from rooki.memory import RookiMemory


class ArchiveTests(unittest.TestCase):
    def test_result_uses_lichess_winner(self):
        board = chess.Board()
        self.assertEqual(lichess_result({"winner": "white"}, board), "1-0")
        self.assertEqual(lichess_result({"winner": "black"}, board), "0-1")
        self.assertEqual(lichess_result({"status": "draw"}, board), "1/2-1/2")

    def test_does_not_guess_resignation_or_timeout_winner(self):
        board = chess.Board()
        self.assertEqual(lichess_result({"status": "resign"}, board), "*")
        self.assertEqual(lichess_result({"status": "outoftime"}, board), "*")
        self.assertEqual(lichess_result({"status": "resign", "winner": "black"}, board), "0-1")

    def test_archives_game_and_persists_real_lessons(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = RookiMemory(Path(directory) / "rooki.sqlite3")
            board = chess.Board()
            board.push_uci("e2e4")
            board.push_uci("e7e5")
            result = archive_game(
                board,
                {"status": "draw"},
                white_name="Rooki",
                black_name="Opponent",
                memory=memory,
                reviewer=lambda _pgn: [
                    "Check for loose pieces before moving.",
                    "Stockfish is not configured; game saved without engine review.",
                ],
            )
            self.assertEqual(result.result, "1/2-1/2")
            self.assertIn('[White "Rooki"]', result.pgn)
            self.assertEqual(result.lessons, ("Check for loose pieces before moving.",))
            self.assertEqual(memory.stats(), {"games": 1, "plies": 2, "lessons": 1})

    def test_incomplete_game_is_saved_as_unfinished(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = RookiMemory(Path(directory) / "rooki.sqlite3")
            result = archive_game(
                chess.Board(), {"status": "aborted"}, memory=memory,
                reviewer=lambda _pgn: [],
            )
            self.assertEqual(result.result, "*")
            self.assertEqual(memory.stats()["games"], 1)


    def test_loss_teaches_rooki_to_be_less_random(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = RookiMemory(Path(directory) / "rooki.sqlite3")
            board = chess.Board()
            result = archive_game(
                board, {"status": "resign", "winner": "white"},
                memory=memory, reviewer=lambda _pgn: [],
                rooki_color=chess.BLACK,
            )
            self.assertEqual(result.result, "1-0")
            self.assertAlmostEqual(memory.get_profile("risk_tolerance"), 0.92)
            brain = BeginnerBrain(memory=memory)
            self.assertAlmostEqual(brain.randomness, 1.35 * 0.92)


if __name__ == "__main__":
    unittest.main()
