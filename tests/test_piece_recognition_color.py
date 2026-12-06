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

    def test_sample_counts_include_zero_count_symbols(self):
        recognizer = PieceRecognizer([("P", self.sample(245)), ("P", self.sample(230)),
                                      ("p", self.sample(12))])
        self.assertEqual(recognizer.sample_counts["P"], 2)
        self.assertEqual(recognizer.sample_counts["p"], 1)
        self.assertEqual(recognizer.sample_counts["."], 0)
        self.assertEqual(len(recognizer.sample_counts), 13)

    def test_load_many_combines_samples_across_theme_profiles(self):
        import json
        import tempfile
        from pathlib import Path
        import base64

        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for index, label in enumerate(("P", "p")):
                ok, encoded = cv2.imencode(".jpg", self.sample(245 if label == "P" else 12))
                self.assertTrue(ok)
                path = Path(folder) / f"theme-{index}.json"
                path.write_text(json.dumps({"samples": [{
                    "label": label,
                    "jpeg": base64.b64encode(encoded.tobytes()).decode("ascii"),
                }]}), encoding="utf-8")
                paths.append(path)
            recognizer = PieceRecognizer.load_many(paths)
            self.assertEqual(recognizer.labels, frozenset({"P", "p"}))
            self.assertEqual(len(recognizer.samples), 2)

    def test_incomplete_calibration_reports_missing_symbols(self):
        recognizer = PieceRecognizer([("P", self.sample(245)), ("p", self.sample(12))])
        self.assertIn(".", recognizer.missing_labels)
        with self.assertRaisesRegex(ValueError, "Calibration is incomplete"):
            recognizer.validate_complete()

    def test_complete_calibration_accepts_all_piece_and_empty_labels(self):
        labels = ".pnbrqkPNBRQK"
        samples = [(label, self.sample((index * 19) % 256)) for index, label in enumerate(labels)]
        recognizer = PieceRecognizer(samples)
        self.assertFalse(recognizer.missing_labels)
        recognizer.validate_complete()

    def test_partial_profile_never_confidently_predicts(self):
        recognizer = PieceRecognizer([("r", self.sample(20))])
        prediction = recognizer.predict(self.sample(20))
        self.assertFalse(prediction.accepted)
        self.assertEqual("?", prediction.label)

    def test_ambiguous_class_match_is_rejected(self):
        sample = self.sample(120)
        recognizer = PieceRecognizer([("r", sample), ("n", sample.copy())])
        prediction = recognizer.predict(sample)
        self.assertFalse(prediction.accepted)
        self.assertEqual("?", prediction.label)
        self.assertEqual(0.0, prediction.margin)

    def test_color_cues_distinguish_light_and_dark_pieces(self):
        white = self.sample(245)
        black = self.sample(12)
        recognizer = PieceRecognizer([("P", white), ("p", black)])
        self.assertEqual(recognizer.predict(white).label, "P")
        self.assertEqual(recognizer.predict(black).label, "p")


if __name__ == "__main__":
    unittest.main()
