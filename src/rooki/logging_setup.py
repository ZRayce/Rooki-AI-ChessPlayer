"""Safe rotating application logging with basic credential redaction."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re


_SECRET_PATTERNS = (
    re.compile(r"(?i)(bearer\\s+)[A-Za-z0-9._~+/=-]+"),
    re.compile(r"(?i)((?:access[_-]?token|client[_-]?secret|api[_-]?key)=)[^&\\s]+"),
    re.compile(r"(?i)((?:LICHESS_BOT_TOKEN|TWITCH_ACCESS_TOKEN)\\s*[:=]\\s*)[^\\s,;]+"),
)


class SecretRedactionFilter(logging.Filter):
    """Redact common token formats from log messages and arguments."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        for pattern in _SECRET_PATTERNS:
            message = pattern.sub(r"\\1[REDACTED]", message)
        record.msg = message
        record.args = ()
        return True


def configure_logging(log_dir: str | Path = "logs", *,
                      level: int = logging.INFO) -> logging.Logger:
    """Configure idempotent console + rotating UTF-8 file logging."""
    directory = Path(log_dir)
    directory.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("rooki")
    logger.setLevel(level)
    logger.propagate = False

    if not any(getattr(handler, "_rooki_handler", False) for handler in logger.handlers):
        formatter = logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        redactor = SecretRedactionFilter()
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        console.addFilter(redactor)
        console._rooki_handler = True  # type: ignore[attr-defined]

        file_handler = RotatingFileHandler(
            directory / "rooki.log",
            maxBytes=2_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.addFilter(SecretRedactionFilter())
        file_handler._rooki_handler = True  # type: ignore[attr-defined]
        logger.addHandler(console)
        logger.addHandler(file_handler)
    return logger
