"""Enforceable safety checks shared by Rooki's adapters.

Prompt instructions improve behavior but are not a security boundary. Every
side effect must still pass these deterministic checks.
"""
from __future__ import annotations

from dataclasses import dataclass

import chess

from .autonomous import MovePlan, position_key


@dataclass(frozen=True)
class GuardrailDecision:
    allowed: bool
    reason: str


def challenge_decision(challenge: dict, allow_users: set[str]) -> GuardrailDecision:
    challenger = str((challenge.get("challenger") or {}).get("id", "")).casefold()
    if not challenger or challenger not in {name.casefold() for name in allow_users}:
        return GuardrailDecision(False, "challenger is not allow-listed")
    if challenge.get("rated") is not False:
        return GuardrailDecision(False, "only explicitly casual challenges are allowed")
    if (challenge.get("variant") or {}).get("key") != "standard":
        return GuardrailDecision(False, "only standard chess is supported")
    if challenge.get("speed") == "ultraBullet":
        return GuardrailDecision(False, "ultraBullet is not supported")
    return GuardrailDecision(True, "allow-listed casual standard challenge")


def move_submission_decision(board: chess.Board, plan: MovePlan,
                             player_color: bool) -> GuardrailDecision:
    if position_key(board) != plan.before_key:
        return GuardrailDecision(False, "move plan was created for a stale position")
    if board.is_game_over():
        return GuardrailDecision(False, "game is over")
    if board.turn != player_color:
        return GuardrailDecision(False, "it is not Rooki's turn")
    try:
        move = chess.Move.from_uci(plan.uci)
    except ValueError:
        return GuardrailDecision(False, "move plan contains invalid UCI")
    if move not in board.legal_moves:
        return GuardrailDecision(False, "move plan is no longer legal")
    if board.san(move) != plan.san:
        return GuardrailDecision(False, "move notation does not match current position")
    resulting = board.copy(stack=True)
    resulting.push(move)
    if position_key(resulting) != plan.after_key:
        return GuardrailDecision(False, "predicted resulting position does not match plan")
    return GuardrailDecision(True, "legal move on the current authoritative position")


def trusted_twitch_controller(user_id: str, broadcaster_id: str,
                              badges: list[dict] | None) -> bool:
    if user_id and user_id == broadcaster_id:
        return True
    return any((badge or {}).get("set_id") in {"moderator", "broadcaster"}
               for badge in (badges or []))


def voice_command_allowed(command_name: str) -> bool:
    """Allow only the small, explicitly implemented local control vocabulary."""
    return command_name in {
        "pause",
        "resume",
        "status",
        "help",
        "set_color",
        "emergency_stop",
        "rescan",
        "explain_move",
        "evaluation",
        "last_move",
        "approve_move",
        "reject_move",
        "mute",
        "unmute",
    }
