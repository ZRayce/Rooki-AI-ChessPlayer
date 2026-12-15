from __future__ import annotations

import unittest

import numpy as np

from rooki.board_geometry import (
    BoardRegion,
    chess_square_to_screen,
    crop_squares,
    screen_square_to_chess,
)


class BoardGeometryTests(unittest.TestCase):
    def test_coordinate_round_trip_both_orientations(self) -> None:
        for orientation in ("white-bottom", "black-bottom"):
            for col in range(8):
                for row in range(8):
                    square = screen_square_to_chess(col, row, orientation)
                    self.assertEqual(
                        (col, row),
                        chess_square_to_screen(square, orientation),
                    )

    def test_orientation_corners(self) -> None:
        self.assertEqual("a8", screen_square_to_chess(0, 0, "white-bottom"))
        self.assertEqual("h1", screen_square_to_chess(7, 7, "white-bottom"))
        self.assertEqual("h1", screen_square_to_chess(0, 0, "black-bottom"))
        self.assertEqual("a8", screen_square_to_chess(7, 7, "black-bottom"))

    def test_square_rectangles_cover_board_without_gaps(self) -> None:
        region = BoardRegion(13, 29, 641, 637)
        for row in range(8):
            for col in range(8):
                left, top, right, bottom = region.square_rect(col, row)
                self.assertEqual(region.left + round(col * region.width / 8), left)
                self.assertEqual(region.top + round(row * region.height / 8), top)
                self.assertEqual(region.left + round((col + 1) * region.width / 8), right)
                self.assertEqual(region.top + round((row + 1) * region.height / 8), bottom)
                if col < 7:
                    self.assertEqual(right, region.square_rect(col + 1, row)[0])
                if row < 7:
                    self.assertEqual(bottom, region.square_rect(col, row + 1)[1]
                    )

    def test_crop_squares_returns_all_64_cells(self) -> None:
        frame = np.zeros((640, 640, 3), dtype=np.uint8)
        crops = list(crop_squares(frame, BoardRegion(0, 0, 640, 640)))
        self.assertEqual(64, len(crops))
        self.assertTrue(all(crop.shape == (80, 80, 3) for _, crop in crops))
        self.assertEqual("a8", crops[0][0])
        self.assertEqual("h1", crops[-1][0])
        black_bottom = list(crop_squares(frame, BoardRegion(0, 0, 640, 640), "black-bottom"))
        self.assertEqual("h1", black_bottom[0][0])
        self.assertEqual("a8", black_bottom[-1][0])


if __name__ == "__main__":
    unittest.main()
