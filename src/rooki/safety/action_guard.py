"""Deterministic precondition verification before any desktop move execution."""
from __future__ import annotations

from dataclasses import dataclass

import chess

from ..core.state_machine import OperatingMode, allows_assisted_moves, allows_automatic_moves
from ..guardrails import GuardrailDecision


@dataclass(frozen=True)
class ActionPreconditions:
    """Snapshot of all safety conditions checked prior to executing a board move."""

    emergency_stopped: bool
    paused: bool
    mode: OperatingMode
    stream_chess_mode: OperatingMode
    window_valid: bool
    capture_fresh: bool
    board_geometry_valid: bool
    position_verified: bool
    desynchronized: bool
    permitted_environment: bool
    move_approved: bool
    board: chess.Board | None
    move_uci: str
    player_color: bool
    expected_position_pending: bool = False


class ActionGuard:
    """Fail-closed action gate enforcing every blueprint safety precondition."""

    @staticmethod
    def check_move_action(pre: ActionPreconditions) -> GuardrailDecision:
        if pre.emergency_stopped:
            return GuardrailDecision(False, "Emergency stop is active")
        if pre.paused:
            return GuardrailDecision(False, "Rooki is paused")
        if not pre.permitted_environment:
            return GuardrailDecision(
                False,
                "Target environment is not confirmed as a permitted local/practice board",
            )
        auto_ok = allows_automatic_moves(pre.mode, pre.stream_chess_mode)
        assisted_ok = allows_assisted_moves(pre.mode, pre.stream_chess_mode)
        if not assisted_ok:
            return GuardrailDecision(
                False, f"Operating mode {pre.mode.label} does not allow live moves"
            )
        if not auto_ok and not pre.move_approved:
            return GuardrailDecision(
                False, "Assisted play mode requires explicit user approval for this move"
            )
        if not pre.window_valid:
            return GuardrailDecision(False, "Selected target window is unavailable or closed")
        if not pre.capture_fresh:
            return GuardrailDecision(False, "Screen capture is stale")
        if not pre.board_geometry_valid:
            return GuardrailDecision(False, "Board geometry is missing or invalid")
        if pre.desynchronized:
            return GuardrailDecision(False, "Board state is desynchronized; rescan required")
        if not pre.position_verified or pre.board is None:
            return GuardrailDecision(False, "Board position is not verified")
        if pre.expected_position_pending:
            return GuardrailDecision(False, "Previous move verification is still pending")
        if pre.board.is_game_over():
            return GuardrailDecision(False, "Game is already over")
        if pre.board.turn != pre.player_color:
            return GuardrailDecision(False, "It is not Rooki's turn")
        try:
            move = chess.Move.from_uci(pre.move_uci)
        except ValueError:
            return GuardrailDecision(False, f"Invalid UCI move: {pre.move_uci!r}")
        if move not in pre.board.legal_moves:
            return GuardrailDecision(
                False, f"Move {pre.move_uci} is not legal in the verified position"
            )
        return GuardrailDecision(True, "All move execution preconditions satisfied")
