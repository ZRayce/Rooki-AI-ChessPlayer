import unittest

import chess

from rooki.legal_moves import board_from_recognition, legal_destinations, legal_moves_from


class LegalMoveTests(unittest.TestCase):
    def test_starting_pawn_destinations(self):
        board = chess.Board()
        self.assertEqual(legal_destinations(board, "e2"), ["e3", "e4"])

    def test_wrong_side_has_no_destinations(self):
        board = chess.Board()
        self.assertEqual(legal_destinations(board, "e7"), [])

    def test_empty_square_has_no_destinations(self):
        board = chess.Board()
        self.assertEqual(legal_destinations(board, "e4"), [])

    def test_midgame_position_without_starting_position_assumption(self):
        board = board_from_recognition(
            {"e1": "K", "e8": "k", "e2": "P", "d7": "p"},
            turn="white",
        )
        self.assertEqual(legal_destinations(board, "e2"), ["e3", "e4"])

    def test_invalid_missing_king_rejected(self):
        with self.assertRaises(ValueError):
            board_from_recognition({"e1": "K", "e2": "P"}, turn="white")

    def test_san_moves(self):
        board = chess.Board()
        self.assertEqual(legal_moves_from(board, "e2"), ["e3", "e4"])


if __name__ == "__main__":
    unittest.main()
