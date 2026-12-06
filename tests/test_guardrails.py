import unittest

import chess

from rooki.autonomous import AutonomousPlayer
from rooki.guardrails import (
    challenge_decision, move_submission_decision, trusted_twitch_controller,
    voice_command_allowed,
)


class FixedBrain:
    def choose_move(self, board):
        return chess.Move.from_uci("e2e4")


class GuardrailTests(unittest.TestCase):
    def test_challenge_requires_allowlist_casual_and_standard(self):
        base = {"challenger": {"id": "trusted"}, "rated": False,
                "variant": {"key": "standard"}, "speed": "rapid"}
        self.assertTrue(challenge_decision(base, {"TRUSTED"}).allowed)
        self.assertFalse(challenge_decision(base, set()).allowed)
        self.assertFalse(challenge_decision({**base, "rated": True}, {"trusted"}).allowed)
        self.assertFalse(challenge_decision(
            {**base, "variant": {"key": "chess960"}}, {"trusted"}).allowed)

    def test_move_guard_rejects_stale_position(self):
        board = chess.Board()
        plan = AutonomousPlayer(FixedBrain()).plan_move(board, "white")
        board.push_uci("d2d4")
        decision = move_submission_decision(board, plan, chess.WHITE)
        self.assertFalse(decision.allowed)
        self.assertIn("stale", decision.reason)

    def test_move_guard_accepts_only_current_legal_plan(self):
        board = chess.Board()
        plan = AutonomousPlayer(FixedBrain()).plan_move(board, "white")
        self.assertTrue(move_submission_decision(board, plan, chess.WHITE).allowed)
        self.assertFalse(move_submission_decision(board, plan, chess.BLACK).allowed)

    def test_twitch_controller_requires_broadcaster_or_mod_badge(self):
        self.assertTrue(trusted_twitch_controller("1", "1", []))
        self.assertTrue(trusted_twitch_controller("2", "1", [{"set_id": "moderator"}]))
        self.assertFalse(trusted_twitch_controller("3", "1", []))

    def test_voice_commands_are_allowlisted(self):
        self.assertTrue(voice_command_allowed("pause"))
        self.assertFalse(voice_command_allowed("run_shell"))


if __name__ == "__main__":
    unittest.main()
