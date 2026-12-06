import unittest

from rooki.stream_smoke import run_smoke


class StreamSmokeTests(unittest.TestCase):
    def test_chess_personality_overlay_and_recovery_work_together(self):
        results = run_smoke()
        self.assertIn("PASS", results["chess"])
        self.assertIn("PASS", results["personality + OBS"])
        self.assertIn("PASS", results["crash recovery"])


if __name__ == "__main__":
    unittest.main()
