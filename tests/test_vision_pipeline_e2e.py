import json
from pathlib import Path
import tempfile
import unittest

import chess
import cv2
import numpy as np

from rooki.board_detection import detect_board_region
from rooki.board_geometry import crop_squares
from rooki.board_tracking import StableBoardTracker
from rooki.legal_moves import board_from_recognition, explain_position_status
from rooki.piece_recognition import create_start_position_profile, recognize_board
from rooki.practice_board import THEMES, render_practice_board_image
from rooki.vision_diagnostics import export_vision_diagnostics


class EndToEndVisionPipelineTests(unittest.TestCase):
    def test_rejects_solid_non_board_square_panel(self):
        frame = np.full((760, 1000, 3), 30, dtype=np.uint8)
        cv2.rectangle(frame, (260, 130), (740, 610), (235, 235, 235), -1)
        cv2.rectangle(frame, (260, 130), (740, 610), (15, 15, 15), 4)
        self.assertIsNone(detect_board_region(frame))

    def test_bootstrap_rejects_inverted_orientation_and_midgame(self):
        start_img, _ = render_practice_board_image(
            chess.Board(), size=640, orientation="white-bottom", theme_name="classic", margin=40
        )
        det = detect_board_region(start_img)
        self.assertIsNotNone(det)
        assert det is not None
        # Inverted orientation must fail loudly
        with self.assertRaisesRegex(ValueError, "orientation"):
            create_start_position_profile(crop_squares(start_img, det.region, "black-bottom"))

        # Heavily emptied board must fail cleanly
        empty_board = chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
        mid_img, _ = render_practice_board_image(
            empty_board, size=640, orientation="white-bottom", theme_name="classic", margin=40
        )
        with self.assertRaisesRegex(ValueError, "starting position"):
            create_start_position_profile(crop_squares(mid_img, det.region, "white-bottom"))

    def test_multi_theme_recognition_with_castling_en_passant_promotion_and_highlights(self):
        for theme in ("classic", "wood", "ocean", "midnight"):
            for orientation in ("white-bottom", "black-bottom"):
                start = chess.Board()
                img0, _ = render_practice_board_image(
                    start, size=560, orientation=orientation, theme_name=theme, margin=40
                )
                det = detect_board_region(img0)
                self.assertIsNotNone(det, f"Board detection failed for {theme}/{orientation}")
                assert det is not None
                self.assertGreaterEqual(det.grid_score, 0.70)
                rec = create_start_position_profile(crop_squares(img0, det.region, orientation))

                # Evaluate leave-one-out profile quality
                ev = rec.evaluate_leave_one_out()
                self.assertGreater(ev.total, 40)
                self.assertGreaterEqual(ev.accepted_accuracy, 0.95)

                # Track captures, castling, last-move highlights, and legal-move dots
                tracker = StableBoardTracker(required_frames=2)
                b = chess.Board()
                for _ in range(2):
                    preds = recognize_board(crop_squares(img0, det.region, orientation), rec)
                    self.assertTrue(all(p.accepted for p in preds.values()))
                    cand = board_from_recognition({sq: p.label for sq, p in preds.items()}, turn="white")
                    tracker.observe(cand)
                self.assertTrue(tracker.stable)

                sequence = ["e2e4", "d7d5", "e4d5", "g8f6", "f1c4", "c7c5", "d5c6", "b8c6", "g1f3", "e7e6", "e1g1"]
                for uci in sequence:
                    mv = chess.Move.from_uci(uci)
                    b.push(mv)
                    img, _ = render_practice_board_image(
                        b, size=560, orientation=orientation, theme_name=theme, margin=40,
                        last_move=mv, legal_dots=("a3", "h3"),
                    )
                    preds = recognize_board(crop_squares(img, det.region, orientation), rec)
                    self.assertTrue(
                        all(p.accepted for p in preds.values()),
                        f"Uncertain square on {theme}/{orientation} after {uci}",
                    )
                    cand = board_from_recognition({sq: p.label for sq, p in preds.items()}, turn="white")
                    tracker.observe(cand)
                    stable = tracker.observe(cand)
                    self.assertIsNotNone(stable, f"Tracker failed on {theme}/{orientation} after {uci}")
                    assert stable is not None
                    self.assertEqual(stable.board_fen(), b.board_fen())
                    self.assertEqual(stable.turn, b.turn)

                # Also verify pawn promotion position works with promoted queen
                promo_board = chess.Board("4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
                promo_board.push_uci("a7a8q")
                promo_img, _ = render_practice_board_image(
                    promo_board, size=560, orientation=orientation, theme_name=theme, margin=40
                )
                preds = recognize_board(crop_squares(promo_img, det.region, orientation), rec)
                self.assertTrue(all(p.accepted for p in preds.values()))
                reconstructed = board_from_recognition({sq: p.label for sq, p in preds.items()}, turn="black")
                self.assertEqual(reconstructed.board_fen(), promo_board.board_fen())

    def test_promotion_aware_piece_count_validation(self):
        # Legitimate promoted 2nd white queen (7 pawns -> 1 missing pawn accounts for 1 extra queen)
        valid_promo = chess.Board("4k3/8/8/8/8/8/PPPPPPP1/RNBQKQNR w - - 0 1")
        self.assertEqual(explain_position_status(valid_promo), [])

        # Impossible 3 white rooks with all 8 white pawns still on board
        impossible = chess.Board("4k3/8/8/8/R7/8/PPPPPPPP/RNBQKBNR w - - 0 1")
        reasons = explain_position_status(impossible)
        self.assertTrue(any("promoted" in r for r in reasons))

    def test_export_vision_diagnostics_writes_sanitized_bundle(self):
        board = chess.Board()
        img, region = render_practice_board_image(board, size=480, margin=20)
        rec = create_start_position_profile(crop_squares(img, region, "white-bottom"))
        preds = recognize_board(crop_squares(img, region, "white-bottom"), rec)
        with tempfile.TemporaryDirectory() as folder:
            report_path = export_vision_diagnostics(
                Path(folder),
                orientation="white-bottom",
                region=region,
                predictions=preds,
                validation_message="Stable position",
                frame=img,
            )
            self.assertTrue(report_path.is_file())
            payload = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["accepted_count"], 64)
            self.assertTrue((Path(folder) / payload["annotated_board_image"]).is_file())


if __name__ == "__main__":
    unittest.main()
