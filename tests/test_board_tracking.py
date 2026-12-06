import unittest

import chess

from rooki.board_tracking import StableBoardTracker


class StableBoardTrackerTests(unittest.TestCase):
    def test_requires_consecutive_matching_observations(self):
        tracker = StableBoardTracker(required_frames=3)
        board = chess.Board()
        self.assertIsNone(tracker.observe(board))
        self.assertIsNone(tracker.observe(board))
        stable = tracker.observe(board)
        self.assertIsNotNone(stable)
        self.assertEqual(stable.fen(), board.fen())
        self.assertTrue(tracker.stable)

    def test_infers_side_to_move_after_one_legal_move(self):
        tracker = StableBoardTracker(required_frames=2)
        start = chess.Board()
        self.assertIsNone(tracker.observe(start))
        self.assertIsNotNone(tracker.observe(start))
        after_white = start.copy()
        after_white.push_uci("e2e4")
        # The screenshot parser still receives the original CLI turn; tracker
        # uses the legal transition to infer that Black is now to move.
        stale_turn_observation = chess.Board(after_white.fen())
        stale_turn_observation.turn = chess.WHITE
        self.assertIsNone(tracker.observe(stale_turn_observation))
        inferred = tracker.observe(stale_turn_observation)
        self.assertIsNotNone(inferred)
        self.assertEqual(inferred.board_fen(), after_white.board_fen())
        self.assertEqual(inferred.turn, chess.BLACK)

    def test_position_change_resets_stability_counter(self):
        tracker = StableBoardTracker(required_frames=2)
        start = chess.Board()
        changed = start.copy()
        changed.push_uci("e2e4")
        self.assertIsNone(tracker.observe(start))
        self.assertIsNotNone(tracker.observe(start))
        self.assertIsNone(tracker.observe(changed))
        self.assertIsNotNone(tracker.observe(changed))

    def test_recovers_unique_two_ply_transition(self):
        tracker = StableBoardTracker(required_frames=2)
        start = chess.Board()
        tracker.observe(start)
        tracker.observe(start)
        after_two = start.copy()
        after_two.push_uci("e2e4")
        after_two.push_uci("e7e5")
        self.assertIsNone(tracker.observe(after_two))
        recovered = tracker.observe(after_two)
        self.assertIsNotNone(recovered)
        self.assertEqual(recovered.board_fen(), after_two.board_fen())
        self.assertEqual(recovered.turn, chess.WHITE)
        self.assertFalse(tracker.desynchronized)
        self.assertIn("two-ply", tracker.last_error)

    def test_skipped_or_illegal_transition_fails_closed(self):
        tracker = StableBoardTracker(required_frames=2)
        start = chess.Board()
        tracker.observe(start)
        tracker.observe(start)
        skipped = start.copy()
        skipped.push_uci("e2e4")
        skipped.push_uci("e7e5")
        skipped.push_uci("g1f3")
        self.assertIsNone(tracker.observe(skipped))
        self.assertIsNone(tracker.observe(skipped))
        self.assertTrue(tracker.desynchronized)
        self.assertIsNone(tracker.board)
        self.assertIn("Press T", tracker.last_error)

    def test_reject_candidate_preserves_last_trusted_board(self):
        tracker = StableBoardTracker(required_frames=2)
        start = chess.Board()
        tracker.observe(start)
        trusted = tracker.observe(start)
        self.assertIsNotNone(trusted)
        tracker.reject_candidate()
        self.assertTrue(tracker.stable)
        self.assertEqual(tracker.board.board_fen(), start.board_fen())

    def test_restore_preserves_checkpoint_history(self):
        tracker = StableBoardTracker(required_frames=2)
        checkpoint = chess.Board()
        checkpoint.push_uci("e2e4")
        tracker.restore(checkpoint)
        observed = chess.Board(checkpoint.board_fen())
        observed.turn = chess.WHITE
        self.assertIsNone(tracker.observe(observed))
        stable = tracker.observe(observed)
        self.assertIsNotNone(stable)
        self.assertEqual(stable.turn, chess.BLACK)
        self.assertEqual(stable.fen(), checkpoint.fen())

    def test_reset_clears_previous_observation(self):
        tracker = StableBoardTracker()
        board = chess.Board()
        tracker.observe(board)
        tracker.reset()
        self.assertFalse(tracker.stable)
        self.assertIsNone(tracker.observe(board))

    def test_rejects_unreasonable_frame_count(self):
        with self.assertRaises(ValueError):
            StableBoardTracker(required_frames=1)


if __name__ == "__main__":
    unittest.main()
