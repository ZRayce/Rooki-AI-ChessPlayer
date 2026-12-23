"""Style-aware move selection combining Stockfish, StrategicBrain, and verified explanations."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import random

import chess

from .brain import BeginnerBrain
from .chess_understanding import detect_move_tactics, explain_move_human
from .stockfish_engine import EngineEvaluation, StockfishEngine
from .strategy import StrategicBrain


class PlayingStyle(str, Enum):
    LEARNING = "learning"
    CASUAL = "casual"
    COMPETITIVE = "competitive"
    DEEP_ANALYSIS = "deep_analysis"
    ENTERTAINER = "entertainer"
    CHALLENGE = "challenge"


class DifficultyLevel(str, Enum):
    AUTO = "auto"
    BEGINNER = "beginner"
    CASUAL = "casual"
    CLUB = "club"
    MASTER = "master"
    MAX = "max"

    @property
    def label(self) -> str:
        return {
            DifficultyLevel.AUTO: "Auto (Follow Style)",
            DifficultyLevel.BEGINNER: "Beginner (~800)",
            DifficultyLevel.CASUAL: "Casual (~1200)",
            DifficultyLevel.CLUB: "Club (~1600)",
            DifficultyLevel.MASTER: "Master (~2100)",
            DifficultyLevel.MAX: "Max Engine",
        }[self]


@dataclass(frozen=True)
class SelectedMove:
    """Verified move choice recording both engine best and style-selected move."""

    move: chess.Move
    uci: str
    san: str
    engine_best_uci: str
    engine_best_san: str
    style: PlayingStyle
    source: str
    evaluation: EngineEvaluation | None
    explanation: str
    tactics: tuple[str, ...]


class MoveSelector:
    """Select verified legal moves according to the active playing style.

    Uses Stockfish when configured and available; falls back cleanly to local
    StrategicBrain / BeginnerBrain so Rooki always plays legal moves even
    without Stockfish installed.
    """

    def __init__(
        self,
        *,
        style: PlayingStyle | str = PlayingStyle.CASUAL,
        difficulty: DifficultyLevel | str = DifficultyLevel.AUTO,
        engine: StockfishEngine | None = None,
        seed: int | None = None,
        challenge_skill: int = 12,
        challenge_movetime_ms: int = 400,
    ) -> None:
        self.style = PlayingStyle(style) if not isinstance(style, PlayingStyle) else style
        self.difficulty = (
            DifficultyLevel(difficulty)
            if not isinstance(difficulty, DifficultyLevel)
            else difficulty
        )
        self.engine = engine
        self.rng = random.Random(seed)
        self.challenge_skill = max(0, min(20, int(challenge_skill)))
        self.challenge_movetime_ms = max(80, int(challenge_movetime_ms))
        self._beginner = BeginnerBrain(seed=seed)
        self._strategic_fast = StrategicBrain(depth=2, seed=seed)
        self._strategic_strong = StrategicBrain(depth=3, seed=seed)

    def select_move(
        self,
        board: chess.Board,
        *,
        style: PlayingStyle | str | None = None,
        difficulty: DifficultyLevel | str | None = None,
    ) -> SelectedMove:
        if not isinstance(board, chess.Board) or not board.is_valid():
            raise ValueError("Move selection requires a verified valid chess.Board.")
        if board.is_game_over():
            raise ValueError("No legal moves: game is already over.")

        active_style = (
            PlayingStyle(style)
            if isinstance(style, str)
            else (style or self.style)
        )
        active_diff = (
            DifficultyLevel(difficulty)
            if isinstance(difficulty, str)
            else (difficulty or self.difficulty)
        )

        # Beginner preset stays fun & approachable even when Stockfish is installed
        if active_diff == DifficultyLevel.BEGINNER and (
            self.engine is None or not self.engine.is_available
        ):
            return self._select_local(board, active_style, active_diff)

        # Try Stockfish first when available
        if self.engine is not None and self.engine.is_available:
            try:
                return self._select_with_stockfish(board, active_style, active_diff)
            except Exception:
                # Fall back safely to local deterministic brain if Stockfish fails
                pass

        return self._select_local(board, active_style, active_diff)

    def _select_with_stockfish(
        self,
        board: chess.Board,
        style: PlayingStyle,
        difficulty: DifficultyLevel = DifficultyLevel.AUTO,
    ) -> SelectedMove:
        assert self.engine is not None
        params: dict[str, int | None] = {
            PlayingStyle.LEARNING: {"skill_level": 2, "movetime_ms": 150, "multipv": 3, "uci_elo": None},
            PlayingStyle.CASUAL: {"skill_level": 8, "movetime_ms": 250, "multipv": 2, "uci_elo": None},
            PlayingStyle.COMPETITIVE: {"skill_level": 18, "movetime_ms": 550, "multipv": 1, "uci_elo": None},
            PlayingStyle.DEEP_ANALYSIS: {"skill_level": 20, "movetime_ms": 1000, "multipv": 3, "uci_elo": None},
            PlayingStyle.ENTERTAINER: {"skill_level": 14, "movetime_ms": 350, "multipv": 4, "uci_elo": None},
            PlayingStyle.CHALLENGE: {
                "skill_level": self.challenge_skill,
                "movetime_ms": self.challenge_movetime_ms,
                "multipv": 1,
                "uci_elo": None,
            },
        }[style]

        if difficulty == DifficultyLevel.BEGINNER:
            params = {"skill_level": 0, "movetime_ms": 120, "multipv": 4, "uci_elo": 1320}
        elif difficulty == DifficultyLevel.CASUAL:
            params = {"skill_level": 5, "movetime_ms": 200, "multipv": 3, "uci_elo": 1350}
        elif difficulty == DifficultyLevel.CLUB:
            params = {"skill_level": 11, "movetime_ms": 320, "multipv": 2, "uci_elo": 1650}
        elif difficulty == DifficultyLevel.MASTER:
            params = {"skill_level": 17, "movetime_ms": 480, "multipv": 1, "uci_elo": 2100}
        elif difficulty == DifficultyLevel.MAX:
            params = {"skill_level": 20, "movetime_ms": 650, "multipv": 1, "uci_elo": None}

        eval_info = self.engine.analyse(
            board,
            skill_level=params["skill_level"],
            movetime_ms=int(params["movetime_ms"] or 300),
            multipv=int(params["multipv"] or 1),
            uci_elo=params["uci_elo"],
        )
        best_move = chess.Move.from_uci(eval_info.best_move_uci)
        chosen = best_move

        if difficulty == DifficultyLevel.BEGINNER and len(eval_info.multipv) >= 2:
            # Play natural human-like beginner moves without always finding deep tactics
            pool = [chess.Move.from_uci(line["uci"]) for line in eval_info.multipv[:4]]
            weights = [0.35, 0.30, 0.20, 0.15][: len(pool)]
            chosen = self.rng.choices(pool, weights=weights, k=1)[0]
        elif (style == PlayingStyle.ENTERTAINER or difficulty == DifficultyLevel.CASUAL) and len(eval_info.multipv) >= 2:
            # Choose varied legal moves within 85cp of best (never hang mate!)
            top_cp = eval_info.multipv[0]["cp_pov"]
            top_mate = eval_info.multipv[0]["mate_in_white"]
            if top_mate is None and top_cp is not None:
                safe_candidates = [
                    chess.Move.from_uci(line["uci"])
                    for line in eval_info.multipv
                    if line["mate_in_white"] is None
                    and line["cp_pov"] is not None
                    and (top_cp - line["cp_pov"]) <= (110 if difficulty == DifficultyLevel.CASUAL else 85)
                ]
                if safe_candidates:
                    chosen = self.rng.choice(safe_candidates)
        elif style == PlayingStyle.LEARNING and len(eval_info.multipv) >= 2:
            # Slightly varied educational play
            pool = [chess.Move.from_uci(line["uci"]) for line in eval_info.multipv[:2]]
            chosen = self.rng.choices(pool, weights=[0.65, 0.35], k=1)[0]

        if chosen not in board.legal_moves:
            chosen = best_move
        san = board.san(chosen)
        tactics = tuple(detect_move_tactics(board, chosen))
        explanation = explain_move_human(board, chosen, eval_info=eval_info)
        return SelectedMove(
            move=chosen,
            uci=chosen.uci(),
            san=san,
            engine_best_uci=best_move.uci(),
            engine_best_san=eval_info.best_move_san,
            style=style,
            source="stockfish",
            evaluation=eval_info,
            explanation=explanation,
            tactics=tactics,
        )

    def _select_local(
        self,
        board: chess.Board,
        style: PlayingStyle,
        difficulty: DifficultyLevel = DifficultyLevel.AUTO,
    ) -> SelectedMove:
        if difficulty == DifficultyLevel.BEGINNER or (
            difficulty == DifficultyLevel.AUTO and style == PlayingStyle.LEARNING
        ):
            chosen = self._beginner.choose_move(board)
            source = "beginner_brain"
        elif difficulty in {DifficultyLevel.MASTER, DifficultyLevel.MAX} or (
            difficulty == DifficultyLevel.AUTO and style in {PlayingStyle.COMPETITIVE, PlayingStyle.DEEP_ANALYSIS}
        ):
            chosen = self._strategic_strong.choose_move(board)
            source = "strategic_brain"
        else:
            chosen = self._strategic_fast.choose_move(board)
            source = "strategic_brain"

        if chosen not in board.legal_moves:
            raise RuntimeError("Local chess policy returned an illegal move.")
        san = board.san(chosen)
        tactics = tuple(detect_move_tactics(board, chosen))
        explanation = explain_move_human(board, chosen)
        return SelectedMove(
            move=chosen,
            uci=chosen.uci(),
            san=san,
            engine_best_uci=chosen.uci(),
            engine_best_san=san,
            style=style,
            source=source,
            evaluation=None,
            explanation=explanation,
            tactics=tactics,
        )
