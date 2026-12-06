"""Crash-safe chess session checkpoints and conservative session watchdogs."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any

import chess


@dataclass(frozen=True)
class RestoredSession:
    board: chess.Board
    metadata: dict[str, Any]
    saved_at: str


class SessionCheckpoint:
    """Persist legal move history atomically; never store credentials or screen pixels."""

    VERSION = 1

    @classmethod
    def save(cls, path: str | Path, board: chess.Board,
             metadata: dict[str, Any] | None = None) -> None:
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        root = board.root()
        payload = {
            "version": cls.VERSION,
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "root_fen": root.fen(),
            "moves": [move.uci() for move in board.move_stack],
            "final_fen": board.fen(),
            "metadata": metadata or {},
        }
        temporary_name = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=destination.parent,
                prefix=destination.name + ".", suffix=".tmp", delete=False,
            ) as handle:
                temporary_name = handle.name
                json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, destination)
        finally:
            if temporary_name and os.path.exists(temporary_name):
                os.unlink(temporary_name)

    @classmethod
    def load(cls, path: str | Path) -> RestoredSession:
        source = Path(path)
        try:
            payload = json.loads(source.read_text(encoding="utf-8"))
            if payload.get("version") != cls.VERSION:
                raise ValueError("Unsupported checkpoint version.")
            board = chess.Board(payload["root_fen"])
            for uci in payload["moves"]:
                move = chess.Move.from_uci(uci)
                if move not in board.legal_moves:
                    raise ValueError(f"Checkpoint contains an illegal move: {uci}")
                board.push(move)
            if board.fen() != payload["final_fen"]:
                raise ValueError("Checkpoint position does not match its recorded move history.")
            metadata = payload.get("metadata", {})
            if not isinstance(metadata, dict):
                raise ValueError("Checkpoint metadata must be an object.")
            return RestoredSession(board, metadata, str(payload["saved_at"]))
        except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Could not read a valid Rooki checkpoint: {exc}") from exc


class SessionWatchdog:
    """Detect stalled frame streams; caller must pause controls when stale."""

    def __init__(self, timeout_seconds: float = 5.0) -> None:
        if timeout_seconds <= 0:
            raise ValueError("Watchdog timeout must be positive.")
        self.timeout_seconds = float(timeout_seconds)
        self.last_heartbeat: float | None = None

    def heartbeat(self, now: float | None = None) -> None:
        self.last_heartbeat = time.monotonic() if now is None else float(now)

    def stale(self, now: float | None = None) -> bool:
        if self.last_heartbeat is None:
            return True
        current = time.monotonic() if now is None else float(now)
        return current - self.last_heartbeat > self.timeout_seconds
