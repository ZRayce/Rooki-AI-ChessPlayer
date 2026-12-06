import unittest

import cv2
import numpy as np

from rooki.piece_recognition import PieceRecognizer


class PieceColorRecognitionTests(unittest.TestCase):
    @staticmethod
    def sample(piece_value):
        image = np.full((80, 80, 3), (90, 150, 90), dtype=np.uint8)
        cv2.circle(image, (40, 40), 19, (piece_value, piece_value, piece_value), -1)
        cv2.circle(image, (40, 40), 12, (piece_value, piece_value, piece_value), -1)
        return image

    def test_color_cues_distinguish_light_and_dark_pieces(self):
        white = self.sample(245)
        black = self.sample(12)
        recognizer = PieceRecognizer([("P", white), ("p", black)])
        self.assertEqual(recognizer.predict(white).label, "P")
        self.assertEqual(recognizer.predict(black).label, "p")


if __name__ == "__main__":
    unittest.main()
