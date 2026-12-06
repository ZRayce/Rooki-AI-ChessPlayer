"""Post-game persistence and Stockfish review for online games."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import chess
import chess.pgn

from .memory import RookiMemory
from .review import review_pgn


@dataclass(frozen=True)
class ArchiveResult:
    game_id: int
    result: str
    pgn: str
    lessons: tuple[str, ...]


def lichess_result(state: dict, board: chess.Board) -> str:
    winner = state.get("winner")
    if winner == "white":
        return "1-0"
    if winner == "black":
        return "0-1"
    status = state.get("status", "")
    if status in {"draw", "stalemate", "insufficient", "repetition", "fiftyMoves"}:
        return "1/2-1/2"
    if status == "mate":
        return "0-1" if board.turn == chess.WHITE else "1-0"
    # A resignation/timeout can happen when either player is to move. The
    # board turn alone does not identify the loser, so never invent a result
    # when the authoritative Lichess winner field is missing.
    if status in {"resign", "outoftime", "timeout"}:
        return "*"
    return "*"


def archive_game(board: chess.Board, state: dict, *, white_name: str = "White",
                 black_name: str = "Black", memory: RookiMemory | None = None,
                 reviewer: Callable[[str], list[str]] | None = None,
                 rooki_color: bool | None = None) -> ArchiveResult:
    """Save the completed game and run coaching only after the game is over."""
    store = memory or RookiMemory()
    result = lichess_result(state, board)
    game = chess.pgn.Game.from_board(board)
    game.headers["White"] = white_name
    game.headers["Black"] = black_name
    game.headers["Result"] = result
    pgn_text = str(game)

    game_id = store.save_game(result, pgn_text, board.ply())
    review = reviewer or review_pgn
    raw_lessons = review(pgn_text)
    lessons: list[str] = []
    for lesson in raw_lessons:
        lowered = lesson.casefold()
        if any(marker in lowered for marker in (
            "stockfish is not configured", "review could not run",
            "could not read the saved pgn",
        )):
            continue
        store.add_lesson(lesson, game_id)
        lessons.append(lesson)

    if rooki_color is not None and result in {"1-0", "0-1"}:
        rooki_won = (rooki_color == chess.WHITE and result == "1-0") or (
            rooki_color == chess.BLACK and result == "0-1"
        )
        if rooki_won:
            updated = store.adjust_profile("risk_tolerance", 0.04, 0.65, 1.35)
            lesson = f"I won this game. I'll keep experimenting a little; my risk setting is {updated:.2f}."
        else:
            updated = store.adjust_profile("risk_tolerance", -0.08, 0.65, 1.35)
            lesson = f"I lost this game. I'll be a little more careful next time; my risk setting is {updated:.2f}."
        store.add_lesson(lesson, game_id)
        lessons.append(lesson)

    return ArchiveResult(game_id, result, pgn_text, tuple(lessons))
