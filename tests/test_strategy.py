import unittest
from unittest.mock import patch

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

    def test_search_scores_threefold_repetition_as_draw(self):
        board = chess.Board()
        for uci in ("g1f3", "g8f6", "f3g1", "f6g8",
                    "g1f3", "g8f6", "f3g1", "f6g8"):
            board.push_uci(uci)
        self.assertTrue(board.is_repetition(3))
        self.assertEqual(StrategicBrain(depth=2)._search(
            board, 2, -float("inf"), float("inf"), 0
        ), 0)

    def test_quiescence_at_depth_cap_searches_check_evasions(self):
        board = chess.Board("4k3/8/8/8/8/8/4r3/4K3 w - - 0 1")
        self.assertTrue(board.is_check())
        evaluated_check_states = []

        def evaluate(position):
            evaluated_check_states.append(position.is_check())
            return 0

        brain = StrategicBrain(depth=1)
        with patch.object(StrategicBrain, "_evaluate", side_effect=evaluate):
            brain._quiescence(board, -float("inf"), float("inf"), 0, remaining=0)
        self.assertTrue(evaluated_check_states)
        self.assertFalse(any(evaluated_check_states))

    def test_analyze_best_move_without_mutating_board(self):
        board = chess.Board("7k/8/8/4q3/8/8/8/K3R3 w - - 0 1")
        before = board.fen()
        result = StrategicBrain(depth=2).analyze_move(board, chess.Move.from_uci("e1e5"))
        self.assertEqual(result.severity, "best")
        self.assertEqual(result.played_move_uci, "e1e5")
        self.assertEqual(result.best_move_uci, "e1e5")
        self.assertEqual(result.centipawn_loss, 0)
        self.assertEqual(board.fen(), before)

    def test_analyze_move_flags_a_mate_missed_for_stalemate(self):
        board = chess.Board("7k/8/5KQ1/8/8/8/P7/8 w - - 0 1")
        result = StrategicBrain(depth=2).analyze_move(
            board, chess.Move.from_uci("a2a3")
        )
        self.assertEqual(result.severity, "blunder")
        self.assertEqual(result.best_move_uci, "g6g7")

    def test_analyze_move_rejects_illegal_move(self):
        board = chess.Board()
        with self.assertRaises(ValueError):
            StrategicBrain(depth=1).analyze_move(board, chess.Move.from_uci("e2e5"))

    def test_analyze_move_validates_threshold_order(self):
        board = chess.Board()
        with self.assertRaises(ValueError):
            StrategicBrain(depth=1).analyze_move(
                board, chess.Move.from_uci("e2e4"),
                inaccuracy_cp=200, mistake_cp=100, blunder_cp=300,
            )

    def test_rejects_unbounded_search_depth(self):
        with self.assertRaises(ValueError):
            StrategicBrain(depth=5)


if __name__ == "__main__":
    unittest.main()
