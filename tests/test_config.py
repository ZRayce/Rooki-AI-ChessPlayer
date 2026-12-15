import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rooki.config import load_env_file


class ConfigTests(unittest.TestCase):
    def test_loads_values_and_ignores_comments(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / ".env"
            path.write_text(
                "# comment\n"
                "ROOKI_NAME=Rooki\n"
                "export TWITCH_CHANNEL='my channel'\n"
                'LICHESS_BOT_TOKEN="token-value"\n'
                "COUNT=3 # inline comment\n"
                "INVALID LINE\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                loaded = load_env_file(path)
                self.assertEqual(os.environ["ROOKI_NAME"], "Rooki")
                self.assertEqual(os.environ["TWITCH_CHANNEL"], "my channel")
                self.assertEqual(os.environ["LICHESS_BOT_TOKEN"], "token-value")
                self.assertEqual(os.environ["COUNT"], "3")
                self.assertEqual(loaded, [
                    "ROOKI_NAME", "TWITCH_CHANNEL", "LICHESS_BOT_TOKEN", "COUNT"
                ])

    def test_process_environment_takes_precedence_by_default(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / ".env"
            path.write_text("ROOKI_MODE=file\n", encoding="utf-8")
            with patch.dict(os.environ, {"ROOKI_MODE": "terminal"}, clear=True):
                self.assertEqual(load_env_file(path), [])
                self.assertEqual(os.environ["ROOKI_MODE"], "terminal")
                self.assertEqual(load_env_file(path, override=True), ["ROOKI_MODE"])
                self.assertEqual(os.environ["ROOKI_MODE"], "file")

    def test_missing_file_is_optional(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(load_env_file(Path(temp) / "missing.env"), [])

    def test_invalid_keys_are_ignored(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / ".env"
            path.write_text("BAD-KEY=value\nGOOD_KEY=value\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(load_env_file(path), ["GOOD_KEY"])
                self.assertNotIn("BAD-KEY", os.environ)


if __name__ == "__main__":
    unittest.main()
