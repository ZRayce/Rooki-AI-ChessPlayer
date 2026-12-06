"""Temporal validation and one-ply turn inference for screenshot-derived positions."""
from __future__ import annotations

import chess


class StableBoardTracker:
    """Require repeated board frames and infer turn from legal one-ply transitions.

    A screenshot does not contain a side-to-move marker. The first position uses
    the operator-supplied turn; subsequent single-move transitions are inferred
    by matching the observed piece placement against legal moves. Ambiguous or
    skipped transitions lock the tracker until the operator explicitly re-syncs.
    """

    def __init__(self, required_frames: int = 2) -> None:
        if not 2 <= int(required_frames) <= 10:
            raise ValueError("required_frames must be between 2 and 10.")
        self.required_frames = int(required_frames)
        self._candidate_fen: str | None = None
        self._candidate_count = 0
        self._trusted_board: chess.Board | None = None
        self.desynchronized = False
        self.last_error: str | None = None

    def reject_candidate(self) -> None:
        """Discard a noisy frame without forgetting the last trusted position."""
        self._candidate_fen = None
        self._candidate_count = 0

    def reset(self) -> None:
        """Explicitly forget the trusted position; next stable frame is a baseline."""
        self.reject_candidate()
        self._trusted_board = None
        self.desynchronized = False
        self.last_error = None

    def observe(self, board: chess.Board) -> chess.Board | None:
        """Return a defensive board copy after stable recognition and turn inference."""
        if not isinstance(board, chess.Board):
            self.reject_candidate()
            raise TypeError("observe expects a python-chess Board.")
        if self.desynchronized:
            return None

        placement = board.board_fen()
        if placement == self._candidate_fen:
            self._candidate_count += 1
        else:
            self._candidate_fen = placement
            self._candidate_count = 1
        if self._candidate_count < self.required_frames:
            return None

        if self._trusted_board is None:
            self._trusted_board = board.copy(stack=True)
            self.last_error = None
            return self._trusted_board.copy(stack=True)

        if placement == self._trusted_board.board_fen():
            self.last_error = None
            return self._trusted_board.copy(stack=True)

        matches: list[chess.Board] = []
        for move in self._trusted_board.legal_moves:
            next_board = self._trusted_board.copy(stack=True)
            next_board.push(move)
            if next_board.board_fen() == placement:
                matches.append(next_board)

        if len(matches) == 1:
            self._trusted_board = matches[0]
            self.last_error = None
            return self._trusted_board.copy(stack=True)

        self.desynchronized = True
        if not matches:
            self.last_error = (
                "Board changed by more than one detectable legal move or the "
                "position is not legal from the last trusted board. Press T to re-sync."
            )
        else:
            self.last_error = (
                "More than one legal move matches this screenshot. Press T to re-sync."
            )
        return None

    @property
    def stable(self) -> bool:
        return self._trusted_board is not None and not self.desynchronized

    @property
    def board(self) -> chess.Board | None:
        return self._trusted_board.copy(stack=True) if self.stable else None
