"""Local console practice mode with persistent learning and Rooki dialogue."""
from __future__ import annotations

import chess
import chess.pgn

from .brain import BeginnerBrain
from .memory import RookiMemory
from .personality import RookiPersonality
from .review import review_pgn


def play_game(*, input_fn=input, output_fn=print, memory=None, brain=None,
              personality=None, reviewer=None):
    """Play a local human-vs-Rooki game; injectable I/O keeps it testable."""
    output_fn("\n♟️ ROOKI.EXE v1.0 — Beginner Chess Streamer")
    output_fn("You are White. Rooki is Black. Type 'help' or 'quit'.\n")

    memory = memory or RookiMemory()
    # Pass the notebook into the brain so its learned risk preference is used.
    brain = brain or BeginnerBrain(memory=memory)
    personality = personality or RookiPersonality(memory=memory)
    reviewer = reviewer or review_pgn

    board = chess.Board()
    game = chess.pgn.Game()
    node = game
    output_fn(personality.game_start())
    output_fn(board)

    while not board.is_game_over():
        if board.turn == chess.WHITE:
            raw = input_fn("\nYour move (SAN): ").strip()
            if raw.lower() == "quit":
                output_fn("Rooki: Okay! Let's review what we learned so far.")
                break
            if raw.lower() == "help":
                output_fn("Examples: e4, Nf3, Bc4, O-O. Type quit to end.")
                continue
            try:
                move = board.parse_san(raw)
            except ValueError:
                output_fn("Rooki: Hmm, that move doesn't look legal. Try SAN like Nf3!")
                continue
            san = board.san(move)
            board.push(move)
            node = node.add_variation(move)
            output_fn(board)
            output_fn(personality.opponent_move(san))
        else:
            move = brain.choose_move(board)
            output_fn(personality.own_move(board, move))
            board.push(move)
            node = node.add_variation(move)
            output_fn(board)

    result = board.result(claim_draw=True) if board.is_game_over() else "*"
    end_status = ("mate" if board.is_checkmate() else
                  "draw" if result == "1/2-1/2" else "finished") if board.is_game_over() else "aborted"
    output_fn(personality.game_end(end_status))
    if result in {"1-0", "0-1"} and hasattr(memory, "adjust_profile"):
        rooki_won = result == "0-1"  # Rooki plays Black in local practice.
        delta = 0.04 if rooki_won else -0.08
        updated = memory.adjust_profile("risk_tolerance", delta, 0.65, 1.35)
        memory.add_lesson(
            f"Practice result: {'win' if rooki_won else 'loss'}. "
            f"My next-game risk preference is {updated:.2f}."
        )
    game.headers["White"], game.headers["Black"], game.headers["Result"] = "You", "Rooki", result
    pgn_text = str(game)
    if board.ply() == 0:
        output_fn("No moves played. Nothing to save.")
        return None

    game_id = memory.save_game(result, pgn_text, board.ply())
    output_fn(f"\nRooki: Saved game #{game_id}. Time to study my mistakes!")
    for lesson in reviewer(pgn_text):
        output_fn(f"📚 Rooki learned: {lesson}")
        if not any(marker in lesson.casefold() for marker in (
            "could not run", "not configured", "review could not run",
        )):
            memory.add_lesson(lesson, game_id)

    stats = memory.stats()
    output_fn(
        f"\nNotebook: {stats['games']} games | {stats['plies']} half-moves | "
        f"{stats['lessons']} lessons"
    )
    output_fn("Every move is a lesson. Every loss is a level up. 💜")
    return game_id


def main():
    play_game()


if __name__ == "__main__":
    main()
