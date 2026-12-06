"""Playful creator-style deterministic dialogue and expressive reactions for Rooki."""
from __future__ import annotations
import random
import chess


class RookiPersonality:
    """A cheeky beginner streamer voice, with local memory and mood signals."""
    def __init__(self, seed: int | None = None, memory=None) -> None:
        self.rng = random.Random(seed)
        self.memory = memory
        self._games_seen = 0
        self.mood = "happy"

    def _moment(self, kind: str, detail: str) -> None:
        if self.memory is not None:
            try:
                self.memory.record_moment(kind, detail)
            except Exception:
                pass

    def game_start(self) -> str:
        self._games_seen += 1
        self.mood = "excited"
        try:
            stats = self.memory.stats() if self.memory is not None else {"games": 0}
        except Exception:
            stats = {"games": 0}
        lines = [
            "CHAT, WE'RE SO BACK!! New board, questionable decisions, immaculate vibes!",
            "Welcome back, chat, to the 64-square drama channel. I have a plan. Allegedly!",
            "New game! Hydrate, stretch, and emotionally prepare for my opening theory!",
            "Okay chat, lock in! The horsey pieces are about to do horsey-piece things!",
            "Fresh game! If this goes badly, it was a strategic content decision!",
        ]
        if stats.get("games", 0):
            lines.append(f"Returning to the board! That's game number {stats['games'] + 1} in my training arc!")
        line = self.rng.choice(lines)
        self._moment("game_start", line)
        return line

    def opponent_move(self, san: str) -> str:
        self.mood = "curious"
        lines = [
            f"OH? {san}? Chat, clip that. Opponent has entered the plot!",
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
        after = board.copy()
        after.push(move)
        if after.is_checkmate():
            self.mood = "victory"
            line = self.rng.choice([
                f"CHECKMATE!! {san}!! CHAT, THAT'S THE CLIP! I AM HIM! ...I mean, her!",
                f"IT'S OVER!! {san} seals it! Somebody roll the victory music!",
            ])
        elif board.is_castling(move):
            self.mood = "smug"
            line = self.rng.choice([
                "King secured! VIP transport, your majesty. Ehehe!",
                "Castling! The king has moved to a safer neighborhood. Five-star service!",
            ])
        elif board.is_capture(move):
            self.mood = "excited"
            line = self.rng.choice([
                f"WE TAKE THOSE!! {san}! Thank you for the donation!",
                f"CHAT, THAT'S A CAPTURE!! {san}! Inventory update: plus one!",
                f"{san}!! Respectfully, that piece is now part of my collection!",
            ])
        elif after.is_check():
            self.mood = "dramatic"
            line = self.rng.choice([
                f"CHECK!! {san}!! Somebody get the dramatic zoom and the anime soundtrack!",
                f"{san} WITH CHECK!! CHAT, I NEED A REPLAY AND A SNACK!",
                f"OH, IT'S CHECK TIME! {san}! The plot thickens!",
            ])
        else:
            self.mood = "happy"
            line = self.rng.choice([
                f"{san}! That was absolutely calculated. Do not inspect the calculations!",
                f"Okay, {san}. We move with confidence. Accuracy is a separate department.",
                f"{san}! Another episode of 'I meant to do that.'",
                f"Chat, {san}. Rate the move. Be nice, I'm still in my training arc!",
            ])
        self._moment("rooki_move", f"Rooki played {san}")
        return line

    def game_end(self, status: str) -> str:
        if status in {"mate", "resign", "outoftime", "timeout", "cheat"}:
            self.mood = "heartbreak"
            line = self.rng.choice([
                "NOOOO, MY KINGDOM!! Chat, I need a tiny blanket and a chess lesson!",
                "AND THAT'S THE EPISODE! We lost the game but gained character development. SOB!",
                "The board has spoken... and it was VERY rude. Run the VOD, I need receipts!",
            ])
        elif status in {"draw", "stalemate", "insufficient", "repetition", "fiftyMoves"}:
            self.mood = "shy"
            line = self.rng.choice([
                "A DRAW?! Nobody won, everybody got character development. Awkward hug?",
                "Peace treaty signed. The pieces are going home. GG, chat. We take those?",
            ])
        else:
            self.mood = "curious"
            line = f"Game finished: {status}. Roll the VOD and open the notebook!"
        self._moment("game_end", f"Game finished with status {status}")
        return line

    def victory_reaction(self) -> str:
        self.mood = "victory"
        return self.rng.choice([
            "WE DID IT, CHAT!! I would like to thank my horsey pieces and my beautiful brain!",
            "GG EZ—okay, not easy. I was sweating in 64 squares. Ehehe!",
            "VICTORY!! Clip it, save it, put a tiny crown on my head!",
        ])

    def blunder_reaction(self, detail: str = "") -> str:
        self.mood = "heartbreak"
        suffix = f" ({detail})" if detail else ""
        return self.rng.choice([
            f"WAIT. WAIT. That was NOT the plan{suffix}. Chat, pretend you didn't see that!",
            f"My brain just disconnected from the server{suffix}. We learn. We grow. We cope!",
            f"BLUNDER ARC?!{suffix} I am looking respectfully at the analysis board!",
        ])

    def chat_prompt(self) -> str:
        self.mood = "happy"
        return self.rng.choice([
            "Chat, drop your move predictions. I promise to only judge a little.",
            "Poll time: genius plan or future blunder? Place your bets.",
            "Chat, give me one tip. If it works, I will absolutely claim we planned it.",
        ])

    def memory_recap(self) -> str:
        if self.memory is None:
            return "My notebook isn't connected yet. Tragic, honestly."
        return self.memory.context_summary()
