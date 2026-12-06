"""Post-game Stockfish coaching. The engine is never used for live move selection."""
from __future__ import annotations
import chess
import chess.engine
import chess.pgn
import io
from .config import STOCKFISH_PATH, REVIEW_DEPTH

def review_pgn(pgn_text: str) -> list[str]:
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
                # White-centric evaluation. A large swing against the mover is a review candidate.
                swing = previous_cp - score if mover == "White" else score - previous_cp
                if swing >= 180:
                    lessons.append(
                        f"Move {((ply + 1) // 2)} ({mover} {san}): the position shifted by about "
                        f"{swing/100:.1f} pawns against {mover}. Review checks, captures, and threats before moving."
                    )
            previous_cp = score
    except (OSError, chess.engine.EngineError) as exc:
        lessons.append(f"Stockfish review could not run: {exc}")
    finally:
        if engine is not None:
            engine.quit()

    if not lessons:
        lessons.append("No large evaluation swings were detected at this review depth. Keep practicing safe development and checking opponent threats.")
    return lessons
