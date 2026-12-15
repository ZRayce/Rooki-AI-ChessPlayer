"""Temporal validation and one-ply/two-ply turn inference for screenshot-derived positions."""
from __future__ import annotations

import chess


class StableBoardTracker:
    """Require repeated board frames and infer turn from legal transitions.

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
        self.last_move: chess.Move | None = None
        self.last_move_san: str | None = None
        self.last_transition_plies: int = 0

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
        self.last_move = None
        self.last_move_san = None
        self.last_transition_plies = 0

    def invalidate_for_orientation_flip(self) -> None:
        """Clear pending candidates after an orientation flip so stale crops cannot merge."""
        self.reject_candidate()
        self.last_error = "Board orientation changed; re-verifying consecutive frames."

    def restore(self, board: chess.Board) -> None:
        """Restore a previously verified checkpoint before observing the live board."""
        if not isinstance(board, chess.Board) or not board.is_valid():
            raise ValueError("A valid chess position is required for tracker restore.")
        self._trusted_board = board.copy(stack=True)
        self.reject_candidate()
        self.desynchronized = False
        self.last_error = "Restored from a verified local session checkpoint."
        self.last_move = board.peek() if board.move_stack else None
        self.last_transition_plies = 0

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
            self.last_transition_plies = 0
            return self._trusted_board.copy(stack=True)

        if placement == self._trusted_board.board_fen():
            self.last_error = None
            self.last_transition_plies = 0
            return self._trusted_board.copy(stack=True)

        matches: list[tuple[chess.Move, str, chess.Board]] = []
        for move in self._trusted_board.legal_moves:
            san = self._trusted_board.san(move)
            next_board = self._trusted_board.copy(stack=True)
            next_board.push(move)
            if next_board.board_fen() == placement:
                matches.append((move, san, next_board))

        if len(matches) == 1:
            move, san, next_board = matches[0]
            self._trusted_board = next_board
            self.last_move = move
            self.last_move_san = san
            self.last_transition_plies = 1
            self.last_error = None
            return self._trusted_board.copy(stack=True)

        if not matches:
            # A delayed screenshot may skip the opponent's move and Rooki's
            # reply. Search exactly two plies; accept only a unique resulting
            # position so a missed frame cannot silently invent game history.
            recovered: list[tuple[chess.Move, str, chess.Board]] = []
            for first_move in self._trusted_board.legal_moves:
                after_first = self._trusted_board.copy(stack=True)
                after_first.push(first_move)
                for second_move in after_first.legal_moves:
                    second_san = after_first.san(second_move)
                    after_second = after_first.copy(stack=True)
                    after_second.push(second_move)
                    if after_second.board_fen() == placement:
                        recovered.append((second_move, second_san, after_second))
                        if len(recovered) > 1:
                            break
                if len(recovered) > 1:
                    break
            if len(recovered) == 1:
                move, san, next_board = recovered[0]
                self._trusted_board = next_board
                self.last_move = move
                self.last_move_san = san
                self.last_transition_plies = 2
                self.desynchronized = False
                self.last_error = "Recovered a uniquely identifiable two-ply transition."
                return self._trusted_board.copy(stack=True)
            self.desynchronized = True
            self.last_error = (
                "Board changed by more than two detectable legal plies or the "
                "position is ambiguous. Press T to re-sync."
            )
        else:
            self.desynchronized = True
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
