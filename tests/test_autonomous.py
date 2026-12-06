import unittest

import chess

from rooki.autonomous import AutonomousPlayer, position_matches


class FixedBrain:
    def __init__(self, uci):
        self.uci = uci

    def choose_move(self, board):
        return chess.Move.from_uci(self.uci)


class AutonomousPlayerTests(unittest.TestCase):
    def test_plans_legal_move_without_mutating_input(self):
        board = chess.Board()
        before = board.fen()
        player = AutonomousPlayer(FixedBrain("e2e4"))
        plan = player.plan_move(board, "white")
        self.assertEqual(plan.uci, "e2e4")
        self.assertEqual(plan.san, "e4")
        self.assertEqual(board.fen(), before)

    def test_refuses_to_move_for_wrong_color(self):
        player = AutonomousPlayer(FixedBrain("e2e4"))
        with self.assertRaisesRegex(ValueError, "not Rooki's turn"):
            player.plan_move(chess.Board(), "black")

    def test_refuses_illegal_brain_output(self):
        player = AutonomousPlayer(FixedBrain("e2e5"))
        with self.assertRaises(RuntimeError):
            player.plan_move(chess.Board(), "white")

    def test_verifies_resulting_position(self):
        board = chess.Board()
        player = AutonomousPlayer(FixedBrain("e2e4"))
        plan = player.plan_move(board, "white")
        observed = board.copy()
        observed.push_uci("e2e4")
        self.assertTrue(player.verify_applied(observed, plan))
        self.assertTrue(position_matches(observed, observed))

    def test_rejects_wrong_observed_position(self):
        board = chess.Board()
        player = AutonomousPlayer(FixedBrain("e2e4"))
        plan = player.plan_move(board, "white")
        self.assertFalse(player.verify_applied(board, plan))

    def test_refuses_move_after_game_over(self):
        board = chess.Board("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1")
        player = AutonomousPlayer(FixedBrain("h8h7"))
        with self.assertRaisesRegex(ValueError, "game is over"):
            player.plan_move(board, "black")


if __name__ == "__main__":
    unittest.main()
