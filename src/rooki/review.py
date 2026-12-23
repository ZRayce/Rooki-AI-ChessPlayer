"""Post-game coaching review using Stockfish (with local StrategicBrain fallback)."""
from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path

import chess
import chess.engine
import chess.pgn

from .chess_understanding import detect_opening
from .config import REVIEW_DEPTH, STOCKFISH_PATH
from .settings import discover_stockfish
from .strategy import StrategicBrain


@dataclass(frozen=True)
class KeyMoment:
    move_number: int
    mover: str
    san: str
    severity: str
    cp_loss: float
    best_move_san: str
    note: str


@dataclass(frozen=True)
class GameReview:
    opening_name: str
    engine_used: str
    total_plies: int
    key_moments: tuple[KeyMoment, ...]
    lessons: tuple[str, ...]
    recurring_themes: tuple[str, ...]


def review_game_detailed(
    pgn_text: str,
    *,
    stockfish_path: str | Path | None = None,
    depth: int | None = None,
) -> GameReview:
    """Analyze a completed PGN and extract key moments, lessons, and themes."""
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        return GameReview(
            opening_name="Unknown",
            engine_used="none",
            total_plies=0,
            key_moments=(),
            lessons=("Could not read the saved PGN for review.",),
            recurring_themes=(),
        )

    moves = list(game.mainline_moves())
    replay = game.board()
    for m in moves:
        replay.push(m)
    opening_info = detect_opening(replay)
    opening_name = f"{opening_info.name} ({opening_info.eco})" if opening_info else "Unclassified Opening"

    resolved_sf = discover_stockfish(stockfish_path or STOCKFISH_PATH or None)
    review_depth = int(depth if depth is not None else REVIEW_DEPTH)
    moments: list[KeyMoment] = []
    themes: set[str] = set()
    engine_used = "local_strategy"

    if resolved_sf is not None and resolved_sf.is_file():
        engine = None
        try:
            engine = chess.engine.SimpleEngine.popen_uci(str(resolved_sf), timeout=5.0)
            engine_used = str(engine.id.get("name", "Stockfish"))
            board = game.board()
            prev_cp: int | None = None
            for ply, move in enumerate(moves, start=1):
                mover = "White" if board.turn == chess.WHITE else "Black"
                san = board.san(move)
                before_info = engine.analyse(board, chess.engine.Limit(depth=min(review_depth, 12)))
                pv = before_info.get("pv") or []
                best_san = board.san(pv[0]) if pv and pv[0] in board.legal_moves else san
                before_score = before_info["score"].pov(chess.WHITE).score(mate_score=10000)
                board.push(move)
                after_info = engine.analyse(board, chess.engine.Limit(depth=min(review_depth, 12)))
                after_score = after_info["score"].pov(chess.WHITE).score(mate_score=10000)
                ref_cp = before_score if before_score is not None else prev_cp
                if after_score is not None and ref_cp is not None:
                    swing = (ref_cp - after_score) if mover == "White" else (after_score - ref_cp)
                    if swing >= 120:
                        severity = "blunder" if swing >= 280 else ("mistake" if swing >= 180 else "inaccuracy")
                        if board.is_check():
                            themes.add("king_safety")
                        if ply <= 16:
                            themes.add("opening_accuracy")
                        elif len(board.piece_map()) <= 12:
                            themes.add("endgame_technique")
                        else:
                            themes.add("tactical_oversight")
                        moments.append(
                            KeyMoment(
                                move_number=(ply + 1) // 2,
                                mover=mover,
                                san=san,
                                severity=severity,
                                cp_loss=float(swing),
                                best_move_san=best_san,
                                note=(
                                    f"Move {(ply + 1) // 2} ({mover} {san}): {severity} "
                                    f"(~{swing / 100:.1f} pawns lost; {best_san} was stronger)."
                                ),
                            )
                        )
                prev_cp = after_score
        except (OSError, chess.engine.EngineError):
            engine_used = "local_strategy"
            moments.clear()
        finally:
            if engine is not None:
                try:
                    engine.quit()
                except Exception:
                    pass

    if engine_used == "local_strategy":
        brain = StrategicBrain(depth=2)
        board = game.board()
        for ply, move in enumerate(moves, start=1):
            mover = "White" if board.turn == chess.WHITE else "Black"
            san = board.san(move)
            if move in board.legal_moves:
                report = brain.analyze_move(board, move)
                if report.severity in {"mistake", "blunder"}:
                    best_move = chess.Move.from_uci(report.best_move_uci)
                    best_san = board.san(best_move) if best_move in board.legal_moves else report.best_move_uci
                    themes.add("tactical_oversight" if ply > 16 else "opening_accuracy")
                    moments.append(
                        KeyMoment(
                            move_number=(ply + 1) // 2,
                            mover=mover,
                            san=san,
                            severity=report.severity,
                            cp_loss=report.centipawn_loss,
                            best_move_san=best_san,
                            note=(
                                f"Move {(ply + 1) // 2} ({mover} {san}): {report.severity} "
                                f"(~{report.centipawn_loss / 100:.1f} pawns; consider {best_san})."
                            ),
                        )
                    )
            board.push(move)

    lessons = [m.note for m in moments[:6]]
    if not lessons:
        lessons.append(
            f"Clean game in the {opening_name}! No major tactical swings detected at this review depth."
        )
    return GameReview(
        opening_name=opening_name,
        engine_used=engine_used,
        total_plies=len(moves),
        key_moments=tuple(moments),
        lessons=tuple(lessons),
        recurring_themes=tuple(sorted(themes)),
    )


def review_pgn(pgn_text: str) -> list[str]:
    """Backwards-compatible PGN coaching review entry point."""
    if not STOCKFISH_PATH:
        return ["Stockfish is not configured; game saved without engine review."]
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        return ["Could not read the saved PGN for review."]

    engine = None
    lessons: list[str] = []
    try:
        engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)
        board = game.board()
        previous_cp = None
        ply = 0
        for move in game.mainline_moves():
            mover = "White" if board.turn == chess.WHITE else "Black"
            san = board.san(move)
            board.push(move)
            ply += 1
            info = engine.analyse(board, chess.engine.Limit(depth=REVIEW_DEPTH))
            score = info["score"].pov(chess.WHITE).score(mate_score=10000)
            if score is not None and previous_cp is not None:
                swing = previous_cp - score if mover == "White" else score - previous_cp
                if swing >= 180:
                    lessons.append(
                        f"Move {((ply + 1) // 2)} ({mover} {san}): the position shifted by about "
                        f"{swing / 100:.1f} pawns against {mover}. Review checks, captures, and threats before moving."
                    )
            previous_cp = score
    except (OSError, chess.engine.EngineError) as exc:
        lessons.append(f"Stockfish review could not run: {exc}")
    finally:
        if engine is not None:
            engine.quit()

    if not lessons:
        lessons.append(
            "No large evaluation swings were detected at this review depth. "
            "Keep practicing safe development and checking opponent threats."
        )
    return lessons
