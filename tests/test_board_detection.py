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

    def test_rejects_empty_frame(self):
        with self.assertRaises(ValueError):
            detect_board_region(np.zeros((0, 0, 3), dtype=np.uint8))


if __name__ == "__main__":
    unittest.main()
