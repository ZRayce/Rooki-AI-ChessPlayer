"""Shared autonomous move pipeline, independent of any chess website.

Website adapters should supply an authoritative python-chess Board, call
plan_move(), submit the returned UCI move, then verify the resulting position
with position_matches(). This module never clicks a website or bypasses a
platform's supported play interface.
"""
from __future__ import annotations

from dataclasses import dataclass

import chess

from .strategy import StrategicBrain


@dataclass(frozen=True)
class MovePlan:
    """A move proposal tied to the exact position it was chosen from."""

    uci: str
    san: str
    before_key: tuple[str, bool, int, int | None]
    after_key: tuple[str, bool, int, int | None]


def position_key(board: chess.Board) -> tuple[str, bool, int, int | None]:
    """Return the position fields needed to verify a legal move was applied."""
    return (
        board.board_fen(),
        board.turn,
        int(board.castling_rights),
        board.ep_square,
    )


def position_matches(expected: chess.Board, observed: chess.Board) -> bool:
    """Compare board placement and turn-relevant state, not move counters."""
    return position_key(expected) == position_key(observed)


class AutonomousPlayer:
    """Choose one legal move for Rooki when her assigned side is to move."""

    def __init__(self, brain: StrategicBrain | None = None) -> None:
        self.brain = brain or StrategicBrain(depth=2)

    @staticmethod
    def _parse_color(color: str | bool) -> bool:
        if color in ("white", chess.WHITE):
            return chess.WHITE
        if color in ("black", chess.BLACK):
            return chess.BLACK
        raise ValueError("player_color must be 'white', 'black', chess.WHITE, or chess.BLACK")

    def plan_move(self, board: chess.Board, player_color: str | bool) -> MovePlan:
        """Propose a legal move without mutating the supplied board."""
        color = self._parse_color(player_color)
        if board.is_game_over():
            raise ValueError("The game is over; Rooki cannot make another move.")
        if board.turn != color:
            raise ValueError("It is not Rooki's turn; wait for the opponent's move.")

        before = position_key(board)
        move = self.brain.choose_move(board)
        if move not in board.legal_moves:
            raise RuntimeError("The chess brain returned an illegal move.")

        san = board.san(move)
        resulting = board.copy(stack=True)
        resulting.push(move)
        return MovePlan(
            uci=move.uci(),
            san=san,
            before_key=before,
            after_key=position_key(resulting),
        )

    def verify_applied(self, board: chess.Board, plan: MovePlan) -> bool:
        """Check that an adapter's observed board reflects the planned move."""
        return position_key(board) == plan.after_key
