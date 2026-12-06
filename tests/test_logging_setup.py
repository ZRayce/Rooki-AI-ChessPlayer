import logging
import tempfile
import unittest
from pathlib import Path

from rooki.logging_setup import SecretRedactionFilter, configure_logging


class LoggingTests(unittest.TestCase):
    def test_redacts_bearer_and_environment_tokens(self):
        record = logging.LogRecord(
            "rooki", logging.INFO, __file__, 1,
            "Authorization: Bearer abc123 LICHESS_BOT_TOKEN=xyz789",
            (), None,
        )
        SecretRedactionFilter().filter(record)
        self.assertNotIn("abc123", record.getMessage())
        self.assertNotIn("xyz789", record.getMessage())
        self.assertIn("[REDACTED]", record.getMessage())

    def test_configure_logging_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            logger = configure_logging(temp)
            count = len(logger.handlers)
            self.assertIs(configure_logging(temp), logger)
            self.assertEqual(len(logger.handlers), count)
            self.assertTrue((Path(temp) / "rooki.log").parent.is_dir())


if __name__ == "__main__":
    unittest.main()
