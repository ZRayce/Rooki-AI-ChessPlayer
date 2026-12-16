"""Tests for board-reading move storytelling, Entertainer vs Coach commentary, and real-time vision triggers."""
from __future__ import annotations

import unittest

import chess
import numpy as np

from rooki.board_geometry import BoardRegion
from rooki.board_tracking import BoardMotionDetector, StableBoardTracker
from rooki.chess_understanding import analyze_move_story
from rooki.personality import RookiPersonality
from rooki.personality_profiles import EVIL_PROFILE


class BoardReadingAndRealtimeVisionTests(unittest.TestCase):
    def test_analyze_move_story_spots_fork_with_named_targets(self) -> None:
        # White Knight plays Nxc7+ forking Black King on e8 and Rook on a8
        b = chess.Board("r3k2r/pppb1ppp/2n5/1N6/8/8/PPPPPPPP/R3K2R w KQkq - 0 1")
        mv = chess.Move.from_uci("b5c7")
        story = analyze_move_story(b, mv)
        self.assertEqual(story.headline, "fork")
        self.assertIn("fork", story.tactics)
        joined = " ".join(story.fork_targets)
        self.assertIn("king on e8", joined)
        self.assertIn("rook on a8", joined)

        p_ent = RookiPersonality(seed=1, commentary_style="entertainer")
        line_ent = p_ent.narrate_verified_move(b, mv, by_rooki=True)
        self.assertIn("Nxc7+", line_ent)
        self.assertIn("king on e8", line_ent)

        p_coach = RookiPersonality(seed=1, commentary_style="coach")
        line_coach = p_coach.narrate_verified_move(b, mv, by_rooki=True)
        self.assertIn("fork", line_coach.lower())
        self.assertIn("rook on a8", line_coach)

    def test_analyze_move_story_spots_blunder_hanging_queen_without_engine(self) -> None:
        # White moves Queen directly onto d5 where Black's knight on c7 can capture it for free!
        b = chess.Board("4k3/2n5/8/8/8/8/3Q4/4K3 w - - 0 1")
        mv = chess.Move.from_uci("d2d5")
        story = analyze_move_story(b, mv)
        self.assertEqual(story.headline, "blunder")
        self.assertEqual(story.hung_own_piece, "queen on d5")

        p_ent = RookiPersonality(seed=2, commentary_style="entertainer")
        line = p_ent.opponent_move("Qd5", board_before=b, move=mv)
        self.assertIn("queen on d5", line)

        p_coach = RookiPersonality(seed=2, commentary_style="coach")
        coach_line = p_coach.opponent_move("Qd5", board_before=b, move=mv)
        self.assertIn("queen on d5", coach_line)
        self.assertIn("undefended", coach_line)

    def test_analyze_move_story_spots_discovered_check_queen_trade_open_file_and_passed_pawn(self) -> None:
        # Discovered check: White Bishop moves off e-file revealing White Rook check on Black King e8
        b_disc = chess.Board("4k3/8/8/8/4B3/8/8/4R1K1 w - - 0 1")
        s_disc = analyze_move_story(b_disc, chess.Move.from_uci("e4c6"))
        self.assertEqual(s_disc.headline, "discovered_check")

        # Queen trade (Black's queen on d5 is defended by pawn on e6 so Qxd5 trades queens)
        b_qt = chess.Board("4k3/8/4p3/3q4/3Q4/8/8/4K3 w - - 0 1")
        s_qt = analyze_move_story(b_qt, chess.Move.from_uci("d4d5"))
        self.assertEqual(s_qt.headline, "queen_trade")

        # Rook claiming open d-file
        b_rf = chess.Board("4k3/ppp2ppp/8/8/8/8/PPP2PPP/R3K3 w - - 0 1")
        s_rf = analyze_move_story(b_rf, chess.Move.from_uci("a1d1"))
        self.assertEqual(s_rf.headline, "rook_open_file")

        # Passed pawn push
        b_pp = chess.Board("4k3/8/8/3P4/8/8/8/4K3 w - - 0 1")
        s_pp = analyze_move_story(b_pp, chess.Move.from_uci("d5d6"))
        self.assertEqual(s_pp.headline, "passed_pawn")

    def test_evil_profile_retains_board_grounding_on_checkmate(self) -> None:
        b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4")
        mv = chess.Move.from_uci("h5f7")
        p_evil = RookiPersonality(seed=5, profile=EVIL_PROFILE, commentary_style="entertainer")
        line = p_evil.narrate_verified_move(b, mv, by_rooki=True)
        self.assertIn("Qxf7#", line)
        self.assertEqual(p_evil.mood, "victory")

    def test_board_motion_detector_and_pending_candidate_flag(self) -> None:
        detector = BoardMotionDetector(diff_threshold=2.0)
        region = BoardRegion(left=10, top=10, width=160, height=160)
        frame1 = np.full((200, 200, 3), 120, dtype=np.uint8)

        # First frame always triggers scan
        self.assertTrue(detector.has_changed(frame1, region))
        detector.mark_scanned(frame1, region)
        # Identical static frame does NOT trigger redundant scan
        self.assertFalse(detector.has_changed(frame1.copy(), region))

        # Moving a piece changes pixels -> immediately triggers fast real-time scan!
        frame2 = frame1.copy()
        frame2[40:90, 40:90] = 240
        self.assertTrue(detector.has_changed(frame2, region))

        # StableBoardTracker reports pending candidate between frame 1 and frame 2
        tracker = StableBoardTracker(required_frames=2)
        b0 = chess.Board()
        self.assertFalse(tracker.has_pending_candidate)
        self.assertIsNone(tracker.observe(b0))
        self.assertTrue(tracker.has_pending_candidate)
        self.assertIsNotNone(tracker.observe(b0))
        self.assertFalse(tracker.has_pending_candidate)


if __name__ == "__main__":
    unittest.main()
