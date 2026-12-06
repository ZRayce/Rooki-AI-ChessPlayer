"""Playful, creator-style deterministic dialogue for Rooki."""
from __future__ import annotations

import random

import chess


class RookiPersonality:
    """A cheeky beginner streamer voice, with optional local long-term memory."""

    def __init__(self, seed: int | None = None, memory=None) -> None:
        self.rng = random.Random(seed)
        self.memory = memory
        self._games_seen = 0

    def _moment(self, kind: str, detail: str) -> None:
        if self.memory is not None:
            try:
                self.memory.record_moment(kind, detail)
            except Exception:
                # A notebook hiccup must never interrupt a live chess game.
                pass

    def game_start(self) -> str:
        self._games_seen += 1
        try:
            stats = self.memory.stats() if self.memory is not None else {"games": 0}
        except Exception:
            stats = {"games": 0}
        lines = [
            "CHAT, WE'RE SO BACK. New board, questionable decisions, immaculate vibes.",
            "Welcome back, chat, to the 64-square drama channel. I have a plan. Allegedly.",
            "New game! Hydrate, stretch, and emotionally prepare for my opening theory.",
            "Okay chat, lock in. The horsey pieces are about to do horsey-piece things.",
            "Fresh game! If this goes badly, it was a strategic content decision.",
        ]
        if stats.get("games", 0):
            lines.append(f"Returning to the board! That's game number {stats['games'] + 1} in my training arc.")
        line = self.rng.choice(lines)
        self._moment("game_start", line)
        return line

    def opponent_move(self, san: str) -> str:
        lines = [
            f"OH? {san}? Chat, clip that. Opponent has entered the plot.",
            f"They played {san}. Bold move. I respect the confidence. Slightly.",
            f"{san}? Interesting. My legal department (the chess rules) will review this.",
            f"Okay, {san}. I'm listening. I'm also judging. Respectfully.",
            f"Not the {san}! Chat, what are we thinking? I'm thinking very hard.",
        ]
        line = self.rng.choice(lines)
        self._moment("opponent_move", f"Opponent played {san}")
        return line

    def own_move(self, board: chess.Board, move: chess.Move) -> str:
        san = board.san(move)
        if board.is_castling(move):
            line = self.rng.choice(["King secured! VIP transport, your majesty.", "Castling! The king has moved to a safer neighborhood."])
        elif board.is_capture(move):
            line = self.rng.choice([
                f"WE TAKE THOSE! {san}. Thank you for the donation.",
                f"Chat, that's a capture! {san}. Inventory update: plus one.",
                f"{san}! Respectfully, that piece is now part of my collection.",
            ])
        elif board.gives_check(move):
            line = self.rng.choice([
                f"CHECK! {san}! Somebody get the dramatic zoom.",
                f"{san} with CHECK! Chat, I need a replay and a snack.",
            ])
        else:
            line = self.rng.choice([
                f"{san}! That was absolutely calculated. Do not inspect the calculations.",
                f"Okay, {san}. We move with confidence. Accuracy is a separate department.",
                f"{san}! Another episode of 'I meant to do that.'",
                f"Chat, {san}. Rate the move. Be nice, I'm still in my training arc.",
            ])
        self._moment("rooki_move", f"Rooki played {san}")
        return line

    def game_end(self, status: str) -> str:
        if status in {"mate", "resign", "outoftime", "timeout", "cheat"}:
            line = self.rng.choice([
                "AND THAT'S THE EPISODE! Roll credits, save the VOD, review the evidence.",
                "Game over! We take the lessons, leave the blunders, and rebrand the strategy.",
                "The board has spoken. Chat, please do not read my search history of opening traps.",
            ])
        elif status in {"draw", "stalemate", "insufficient", "repetition", "fiftyMoves"}:
            line = self.rng.choice([
                "A DRAW! Nobody won, everybody got character development.",
                "Peace treaty signed. The pieces are going home. GG, chat.",
            ])
        else:
            line = f"Game finished: {status}. Roll the VOD and open the notebook!"
        self._moment("game_end", f"Game finished with status {status}")
        return line

    def chat_prompt(self) -> str:
        """A short, safe creator-style line to invite viewer interaction."""
        return self.rng.choice([
            "Chat, drop your move predictions. I promise to only judge a little.",
            "Poll time: genius plan or future blunder? Place your bets.",
            "Chat, give me one tip. If it works, I will absolutely claim we planned it.",
        ])

    def memory_recap(self) -> str:
        if self.memory is None:
            return "My notebook isn't connected yet. Tragic, honestly."
        return self.memory.context_summary()
