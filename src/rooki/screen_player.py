"""Helpers for screen-first autonomous play on a recognized local board."""
from __future__ import annotations

import chess

from .autonomous import AutonomousPlayer, MovePlan
from .guardrails import GuardrailDecision, move_submission_decision


def color_for_seat(seat: str, orientation: str) -> bool:
    """Resolve the side occupying the top/bottom edge of the visible board."""
    if seat not in {"top", "bottom", "white", "black"}:
        raise ValueError("seat must be top, bottom, white, or black")
    if orientation not in {"white-bottom", "black-bottom"}:
        raise ValueError("orientation must be white-bottom or black-bottom")
    if seat == "white":
        return chess.WHITE
    if seat == "black":
        return chess.BLACK
    bottom_color = chess.WHITE if orientation == "white-bottom" else chess.BLACK
    return bottom_color if seat == "bottom" else not bottom_color


def plan_screen_move(
    board: chess.Board,
    *,
    seat: str,
    orientation: str,
    player: AutonomousPlayer | None = None,
) -> tuple[MovePlan, GuardrailDecision]:
    """Plan a move for the assigned screen seat and re-check all guardrails."""
    color = color_for_seat(seat, orientation)
    planner = player or AutonomousPlayer()
    plan = planner.plan_move(board, color)
    decision = move_submission_decision(board, plan, color)
    return plan, decision
