import unittest

import chess

from rooki.strategy import StrategicBrain


class StrategicBrainTests(unittest.TestCase):
    def test_finds_mate_in_one(self):
        board = chess.Board(
            "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"
        )
        brain = StrategicBrain(depth=2, seed=1)
        move = brain.choose_move(board)
        board.push(move)
        self.assertTrue(board.is_checkmate())

    def test_returns_legal_move_without_mutating_position(self):
        board = chess.Board()
        before = board.fen()
        move = StrategicBrain(depth=2, seed=3).choose_move(board)
        self.assertIn(move, board.legal_moves)
        self.assertEqual(board.fen(), before)

    def test_takes_free_queen(self):
        board = chess.Board("7k/8/8/4q3/8/8/8/K3R3 w - - 0 1")
        move = StrategicBrain(depth=2, seed=2).choose_move(board)
        self.assertEqual(move.uci(), "e1e5")

    def test_rejects_unbounded_search_depth(self):
        with self.assertRaises(ValueError):
            StrategicBrain(depth=5)


if __name__ == "__main__":
    unittest.main()
