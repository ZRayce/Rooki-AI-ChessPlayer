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
            fake_engine = unittest.mock.MagicMock()
            fake_engine.id = {"name": "Stockfish test"}
            with patch("chess.engine.SimpleEngine.popen_uci", return_value=fake_engine) as launch:
                checks = run_checks(
                    voice_model=model,
                    piece_samples=samples,
                    stockfish_path=engine,
                )
        statuses = {check.name: check.status for check in checks}
        self.assertEqual(statuses["Vosk voice model"], "OK")
        self.assertEqual(statuses["Stockfish"], "OK")
        self.assertIn("UCI handshake passed", next(c.detail for c in checks if c.name == "Stockfish"))
        self.assertEqual(statuses["Piece calibration"], "OK")
        launch.assert_called_once()
        fake_engine.ping.assert_called_once()
        fake_engine.quit.assert_called_once()

    def test_stockfish_startup_failure_is_a_warning(self):
        with tempfile.TemporaryDirectory() as temp:
            engine = Path(temp) / "broken-engine"
            engine.write_text("not an engine", encoding="utf-8")
            with patch("chess.engine.SimpleEngine.popen_uci", side_effect=OSError("bad binary")):
                checks = run_checks(stockfish_path=engine)
        stockfish = next(check for check in checks if check.name == "Stockfish")
        self.assertEqual(stockfish.status, "WARN")
        self.assertIn("UCI startup failed", stockfish.detail)


if __name__ == "__main__":
    unittest.main()
