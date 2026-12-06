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

    def test_position_change_resets_stability_counter(self):
        tracker = StableBoardTracker(required_frames=2)
        start = chess.Board()
        changed = start.copy()
        changed.push_uci("e2e4")
        self.assertIsNone(tracker.observe(start))
        self.assertIsNotNone(tracker.observe(start))
        self.assertIsNone(tracker.observe(changed))
        self.assertIsNotNone(tracker.observe(changed))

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
