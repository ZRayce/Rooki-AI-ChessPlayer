"""Deterministic character dialogue for Rooki; no language model required."""
from __future__ import annotations

import random

import chess


class RookiPersonality:
    def __init__(self, seed: int | None = None) -> None:
        self.rng = random.Random(seed)

    def game_start(self) -> str:
        return self.rng.choice([
            "New game! Okay, brain, please cooperate this time.",
            "Hehe, a fresh board. Let's see what happens!",
            "I'm ready! I definitely have a plan. Probably.",
        ])

    def opponent_move(self, san: str) -> str:
        return self.rng.choice([
            f"Oh, {san}? Interesting. I was watching that square!",
            f"They played {san}. Okay, okay, I see you.",
            f"{san}? Hm. Let me think about this one.",
        ])

    def own_move(self, board: chess.Board, move: chess.Move) -> str:
        san = board.san(move)
        if board.is_castling(move):
            return self.rng.choice(["Castling! Safety first. Mostly.", "Tiny king road trip!"])
        if board.is_capture(move):
            return self.rng.choice([
                f"Got it! {san}. That piece looked lonely.",
                f"A capture! {san}. I'll take that, thank you.",
            ])
        if board.gives_check(move):
            return self.rng.choice([f"Check! {san}! Did you see that?", f"{san}. Check! I'm learning!"])
        return self.rng.choice([
            f"I'll try {san}. Seems reasonable!",
            f"{san}! I hope future-me approves.",
            f"Okay, {san}. One move at a time.",
        ])

    def game_end(self, status: str) -> str:
        if status in {"mate", "resign", "outoftime", "timeout", "cheat"}:
            return self.rng.choice([
                "And that's the game! I learned a little more today.",
                "Game over. Okay, notebook time. What did I miss?",
            ])
        if status in {"draw", "stalemate", "insufficient", "repetition", "fiftyMoves"}:
            return "A draw! Nobody wins, but I still learned something."
        return f"Game finished: {status}. Let's save the lesson."
