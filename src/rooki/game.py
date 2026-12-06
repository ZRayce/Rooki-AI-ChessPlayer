from __future__ import annotations
import chess
import chess.pgn
import io
from .brain import BeginnerBrain
from .memory import RookiMemory
from .review import review_pgn

def main():
    print("\\n♟️ ROOKI.EXE v0.2 — Beginner Chess Brain")
    print("You are White. Rooki is Black. Type 'help' or 'quit'.\\n")
    memory, brain = RookiMemory(), BeginnerBrain()
    board, game = chess.Board(), chess.pgn.Game()
    node = game
    print(board)

    while not board.is_game_over():
        if board.turn == chess.WHITE:
            raw = input("\\nYour move (SAN): ").strip()
            if raw.lower() == "quit":
                print("Rooki: Okay! Let's review what we learned so far.")
                break
            if raw.lower() == "help":
                print("Examples: e4, Nf3, Bc4, O-O. Type quit to end.")
                continue
            try:
                move = board.parse_san(raw)
            except ValueError:
                print("Rooki: Hmm, that move doesn't look legal. Try SAN like Nf3!")
                continue
            board.push(move)
            node = node.add_variation(move)
            print(board)
        else:
            move = brain.choose_move(board)
            san = board.san(move)
            board.push(move)
            node = node.add_variation(move)
            print(f"\\nRooki: Uhhh... I think I'll try {san}! ✨")
            print(board)

    result = board.result(claim_draw=True) if board.is_game_over() else "*"
    game.headers["White"], game.headers["Black"], game.headers["Result"] = "You", "Rooki", result
    pgn_text = str(game)
    if board.ply() == 0:
        print("No moves played. Nothing to save.")
        return

    game_id = memory.save_game(result, pgn_text, board.ply())
    print(f"\\nRooki: Saved game #{game_id}. Time to study my mistakes!")
    for lesson in review_pgn(pgn_text):
        print(f"📚 Rooki learned: {lesson}")
        if "could not run" not in lesson.lower() and "not configured" not in lesson.lower():
            memory.add_lesson(lesson, game_id)

    stats = memory.stats()
    print(f"\\nNotebook: {stats['games']} games | {stats['plies']} half-moves | {stats['lessons']} lessons")
    print("Next: make the lesson notebook influence her training choices. 💜")
