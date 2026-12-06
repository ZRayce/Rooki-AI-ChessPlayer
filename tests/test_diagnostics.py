import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rooki.diagnostics import run_checks


class DiagnosticsTests(unittest.TestCase):
    def test_never_reports_secret_values(self):
        with patch.dict(os.environ, {
            "LICHESS_BOT_TOKEN": "super-secret-token",
            "TWITCH_CLIENT_ID": "client-secret-id",
            "TWITCH_ACCESS_TOKEN": "twitch-secret",
            "TWITCH_CHANNEL": "rooki",
        }, clear=True):
            checks = run_checks(piece_samples="missing.json")
        details = " ".join(check.detail for check in checks)
        self.assertNotIn("super-secret-token", details)
        self.assertNotIn("twitch-secret", details)
        self.assertIn("configured (value hidden)", details)

    def test_partial_twitch_configuration_warns(self):
        with patch.dict(os.environ, {"TWITCH_CLIENT_ID": "client"}, clear=True):
            checks = run_checks(piece_samples="missing.json")
        twitch = next(check for check in checks if check.name == "Twitch chat")
        self.assertEqual(twitch.status, "WARN")

    def test_valid_optional_paths_are_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            model = root / "model"
            model.mkdir()
            engine = root / "stockfish.exe"
            engine.write_text("placeholder", encoding="utf-8")
            samples = root / "samples.json"
            samples.write_text("{}", encoding="utf-8")
            checks = run_checks(
                voice_model=model,
                piece_samples=samples,
                stockfish_path=engine,
            )
        statuses = {check.name: check.status for check in checks}
        self.assertEqual(statuses["Vosk voice model"], "OK")
        self.assertEqual(statuses["Stockfish"], "OK")
        self.assertEqual(statuses["Piece calibration"], "OK")


if __name__ == "__main__":
    unittest.main()
