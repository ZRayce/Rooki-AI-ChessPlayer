import unittest

import chess

from rooki.screen_player import color_for_seat, plan_screen_move


class ScreenPlayerTests(unittest.TestCase):
    def test_seat_maps_to_color_for_both_orientations(self):
        self.assertEqual(color_for_seat("bottom", "white-bottom"), chess.WHITE)
        self.assertEqual(color_for_seat("top", "white-bottom"), chess.BLACK)
        self.assertEqual(color_for_seat("bottom", "black-bottom"), chess.BLACK)
        self.assertEqual(color_for_seat("top", "black-bottom"), chess.WHITE)

    def test_explicit_colors_ignore_orientation(self):
        self.assertEqual(color_for_seat("white", "black-bottom"), chess.WHITE)
        self.assertEqual(color_for_seat("black", "white-bottom"), chess.BLACK)

    def test_rejects_unknown_seat_or_orientation(self):
        with self.assertRaises(ValueError):
            color_for_seat("left", "white-bottom")
        with self.assertRaises(ValueError):
            color_for_seat("top", "rotated")

    def test_plans_only_when_rookis_assigned_side_is_to_move(self):
        board = chess.Board()
        plan, decision = plan_screen_move(
            board, seat="bottom", orientation="white-bottom"
        )
        self.assertTrue(decision.allowed)
        self.assertIn(chess.Move.from_uci(plan.uci), board.legal_moves)
        with self.assertRaisesRegex(ValueError, "not Rooki's turn"):
            plan_screen_move(board, seat="top", orientation="white-bottom")


if __name__ == "__main__":
    unittest.main()
