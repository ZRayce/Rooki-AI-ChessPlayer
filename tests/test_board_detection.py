import unittest

import cv2
import numpy as np

from rooki.board_detection import detect_board_region


class BoardDetectionTests(unittest.TestCase):
    @staticmethod
    def board_frame():
        frame = np.full((760, 1000, 3), 45, dtype=np.uint8)
        left, top, size = 260, 130, 480
        cell = size // 8
        for row in range(8):
            for col in range(8):
                value = 225 if (row + col) % 2 else 95
                cv2.rectangle(
                    frame,
                    (left + col * cell, top + row * cell),
                    (left + (col + 1) * cell, top + (row + 1) * cell),
                    (value, value, value), -1,
                )
        cv2.rectangle(frame, (left, top), (left + size, top + size), (245, 245, 245), 5)
        return frame, left, top, size

    def test_detects_large_square_board(self):
        frame, left, top, size = self.board_frame()
        result = detect_board_region(frame)
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result.region.left, left, delta=5)
        self.assertAlmostEqual(result.region.top, top, delta=5)
        self.assertAlmostEqual(result.region.width, size, delta=8)
        self.assertGreaterEqual(result.confidence, 0.70)

    def test_rejects_frame_without_board(self):
        frame = np.full((600, 800, 3), 127, dtype=np.uint8)
        self.assertIsNone(detect_board_region(frame))

    def test_rejects_invalid_area_threshold(self):
        frame, _, _, _ = self.board_frame()
        with self.assertRaises(ValueError):
            detect_board_region(frame, min_area_ratio=0)

    def test_rejects_unsupported_color_channels(self):
        frame = np.zeros((400, 400, 2), dtype=np.uint8)
        with self.assertRaises(ValueError):
            detect_board_region(frame)

    def test_snaps_padded_dark_border_to_inner_grid(self):
        frame = np.full((900, 1200, 3), 24, dtype=np.uint8)
        left, top, size = 300, 140, 512
        # Dark outer bezel around the true 8x8 playing grid (like Lichess/Chess.com frames)
        cv2.rectangle(frame, (left - 14, top - 14), (left + size + 14, top + size + 14), (60, 48, 38), -1)
        cell = size // 8
        for row in range(8):
            for col in range(8):
                bgr = (181, 217, 240) if (row + col) % 2 == 0 else (99, 136, 181)
                cv2.rectangle(
                    frame,
                    (left + col * cell, top + row * cell),
                    (left + (col + 1) * cell, top + (row + 1) * cell),
                    bgr, -1,
                )
        result = detect_board_region(frame)
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result.region.left, left, delta=6)
        self.assertAlmostEqual(result.region.top, top, delta=6)
        self.assertAlmostEqual(result.region.width, size, delta=8)
        self.assertAlmostEqual(result.region.height, size, delta=8)

    def test_auto_detect_start_orientation_flips_inverted_move1(self):
        from pathlib import Path
        import tempfile
        import chess
        from rooki.board_geometry import crop_squares
        from rooki.piece_recognition import create_start_position_profile
        from rooki.practice_board import render_practice_board_image
        from rooki.vision import detect_start_orientation

        frame, region = render_practice_board_image(
            chess.Board(), size=480, orientation="white-bottom", theme_name="wood"
        )
        with tempfile.TemporaryDirectory() as tmp:
            rec = create_start_position_profile(
                list(crop_squares(frame, region, "white-bottom")),
                Path(tmp) / "samples.json",
            )
            # Passing inverted orientation should auto-detect true white-bottom!
            self.assertEqual(
                detect_start_orientation(frame, region, rec, "black-bottom"),
                "white-bottom",
            )
            # Passing already-correct orientation should return None (no flip!)
            self.assertIsNone(
                detect_start_orientation(frame, region, rec, "white-bottom")
            )

    def test_rejects_empty_frame(self):
        with self.assertRaises(ValueError):
            detect_board_region(np.zeros((0, 0, 3), dtype=np.uint8))


if __name__ == "__main__":
    unittest.main()
