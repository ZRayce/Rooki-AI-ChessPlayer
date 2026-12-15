"""Viewer 'Chat Votes Next Move' poll engine for Twitch, YouTube Live, Kick, and Simulator.

Validates every viewer move vote against the live verified `chess.Board`, tracks one
changeable vote per viewer, and returns live top-N standings for OBS overlays and UI.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
import threading
import time
import chess


_VOTE_PREFIX_RE = re.compile(r"^(?:!vote|!move|vote|play)\s+(.+)$", re.IGNORECASE)
_SAN_CLEAN_RE = re.compile(r"^[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?[+#]?$|^O-O(?:-O)?[+#]?$")
_UCI_RE = re.compile(r"^[a-h][1-8][a-h][1-8][qrbn]?$", re.IGNORECASE)


@dataclass(frozen=True)
class PollChoice:
    san: str
    uci: str
    votes: int
    percent: int


class MoveVotePoll:
    """Thread-safe live viewer move-voting poll validated strictly against chess legality."""

    def __init__(self, duration_seconds: float = 25.0) -> None:
        self._lock = threading.Lock()
        self.duration_seconds = max(5.0, float(duration_seconds))
        self.active = False
        self.started_at = 0.0
        self.ends_at = 0.0
        self._board_fen = ""
        self._votes: dict[str, tuple[str, str]] = {}  # voter_id -> (uci, san)

    def start(self, board: chess.Board, *, duration_seconds: float | None = None) -> None:
        if not isinstance(board, chess.Board) or board.is_game_over():
            raise ValueError("Cannot start a move poll on a finished or invalid board.")
        dur = max(5.0, float(duration_seconds if duration_seconds is not None else self.duration_seconds))
        with self._lock:
            self.duration_seconds = dur
            self.active = True
            self.started_at = time.monotonic()
            self.ends_at = self.started_at + dur
            self._board_fen = board.fen()
            self._votes.clear()

    def stop(self) -> None:
        with self._lock:
            self.active = False

    def remaining_seconds(self, now: float | None = None) -> float:
        with self._lock:
            if not self.active:
                return 0.0
            t = time.monotonic() if now is None else now
            return max(0.0, self.ends_at - t)

    def parse_vote(self, text: str, board: chess.Board) -> chess.Move | None:
        """Extract a legal chess move from a viewer chat message, or None if not a valid vote."""
        raw = text.strip()
        if not raw or len(raw) > 40:
            return None
        m = _VOTE_PREFIX_RE.match(raw)
        token = m.group(1).strip().split()[0] if m else raw.split()[0]
        token = token.strip(".,!?:;()[]{}")
        if not token:
            return None

        # Normalize castling zeros
        upper = token.upper()
        if upper in {"0-0", "O-O"}:
            token = "O-O"
        elif upper in {"0-0-0", "O-O-O"}:
            token = "O-O-O"

        if _UCI_RE.match(token):
            try:
                mv = chess.Move.from_uci(token.lower())
                if mv in board.legal_moves:
                    return mv
            except ValueError:
                pass

        # Try SAN (case-sensitive first, then smart piece-letter capitalization for e.g. 'nf3')
        candidates = [token]
        if len(token) >= 3 and token[0] in "kqrbn" and token[1] in "abcdefgh12345678x":
            candidates.append(token[0].upper() + token[1:])
        for cand in candidates:
            if not _SAN_CLEAN_RE.match(cand):
                continue
            try:
                mv = board.parse_san(cand)
                if mv in board.legal_moves:
                    return mv
            except ValueError:
                continue
        return None

    def record_vote(self, voter_id: str, text: str, board: chess.Board) -> str | None:
        """Record or update `voter_id`'s legal move vote; returns SAN if counted, else None."""
        with self._lock:
            if not self.active:
                return None
            if self._board_fen and board.fen() != self._board_fen:
                return None
            mv = self.parse_vote(text, board)
            if mv is None:
                return None
            san = board.san(mv)
            self._votes[voter_id.strip().casefold() or "anon"] = (mv.uci(), san)
            return san

    def standings(self, limit: int = 4) -> tuple[list[PollChoice], int]:
        """Return `(top_choices, total_votes)` sorted by vote count descending."""
        with self._lock:
            total = len(self._votes)
            if total == 0:
                return [], 0
            counts = Counter(self._votes.values())
            out = [
                PollChoice(
                    san=san,
                    uci=uci,
                    votes=cnt,
                    percent=round((cnt / total) * 100),
                )
                for (uci, san), cnt in counts.most_common(max(1, limit))
            ]
            return out, total

    def winning_move(self, board: chess.Board) -> chess.Move | None:
        choices, total = self.standings(limit=1)
        if not choices or total == 0:
            return None
        try:
            mv = chess.Move.from_uci(choices[0].uci)
            return mv if mv in board.legal_moves else None
        except ValueError:
            return None

    def summary_text(self, limit: int = 3) -> str:
        choices, total = self.standings(limit=limit)
        if not choices:
            return "Chat Vote open! Type a move (e.g. e4, Nf3)!"
        parts = [f"{c.san} ({c.percent}%)" for c in choices]
        return f"Chat Vote ({total}): " + "  |  ".join(parts)
