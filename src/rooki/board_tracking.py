"""Temporal validation for screenshot-derived chess positions."""
from __future__ import annotations

import chess


class StableBoardTracker:
    """Require repeated identical observations before a board can drive actions.

    Screenshot OCR is noisy during animations and window redraws. This tracker
    deliberately prefers a short delay over acting on a one-frame hallucination.
    """

    def __init__(self, required_frames: int = 2) -> None:
        if not 2 <= int(required_frames) <= 10:
            raise ValueError("required_frames must be between 2 and 10.")
        self.required_frames = int(required_frames)
        self._fen: str | None = None
        self._count = 0
        self._board: chess.Board | None = None

    def reset(self) -> None:
        self._fen = None
        self._count = 0
        self._board = None

    def observe(self, board: chess.Board) -> chess.Board | None:
        """Return a defensive board copy only after consecutive matching frames."""
        if not isinstance(board, chess.Board):
            self.reset()
            raise TypeError("observe expects a python-chess Board.")
        fen = board.fen()
        if fen == self._fen:
            self._count += 1
        else:
            self._fen = fen
            self._count = 1
            self._board = board.copy(stack=True)
        if self._count < self.required_frames:
            return None
        return self._board.copy(stack=True) if self._board is not None else None

    @property
    def stable(self) -> bool:
        return self._count >= self.required_frames and self._board is not None
