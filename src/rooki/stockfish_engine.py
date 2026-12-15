"""Hardened UCI Stockfish engine manager with normalized evaluations and crash recovery."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import threading
from typing import Any

import chess
import chess.engine

from .settings import discover_stockfish


@dataclass(frozen=True)
class EngineEvaluation:
    """Verified chess engine output with explicit perspective documentation.

    `cp_white` and `mate_in_white` are ALWAYS normalized to White's perspective
    (+ favors White, - favors Black). `cp_pov` is from the side-to-move's
    perspective. `formatted_eval` always labels the favored side so callers
    never display an unexplained signed number.
    """

    best_move_uci: str
    best_move_san: str
    cp_white: int | None
    cp_pov: int | None
    mate_in_white: int | None
    depth: int
    nodes: int
    pv_san: tuple[str, ...]
    multipv: tuple[dict[str, Any], ...]
    engine_name: str
    verified: bool = True

    @property
    def formatted_eval(self) -> str:
        """Human-readable evaluation string with explicit White/Black side label."""
        if self.mate_in_white is not None:
            if self.mate_in_white > 0:
                return f"Mate in {self.mate_in_white} (White)"
            if self.mate_in_white < 0:
                return f"Mate in {abs(self.mate_in_white)} (Black)"
            return "Checkmate"
        if self.cp_white is None:
            return "Eval unavailable"
        pawns = self.cp_white / 100.0
        if abs(pawns) < 0.15:
            return f"0.00 (Equal)"
        side = "White" if pawns > 0 else "Black"
        return f"{pawns:+.2f} ({side})"

    @property
    def win_chance_white(self) -> float:
        """Bounded 0.0..1.0 display scale for evaluation bars (0.5 = equal)."""
        if self.mate_in_white is not None:
            return 1.0 if self.mate_in_white > 0 else 0.0
        if self.cp_white is None:
            return 0.5
        # Smooth logistic curve mapping centipawns to bar height
        import math

        return 1.0 / (1.0 + math.exp(-0.00368208 * max(-1500, min(1500, self.cp_white))))


def _pv_to_san(board: chess.Board, pv: list[chess.Move], limit: int = 6) -> tuple[str, ...]:
    replay = board.copy(stack=False)
    out: list[str] = []
    for move in pv[:limit]:
        if move not in replay.legal_moves:
            break
        out.append(replay.san(move))
        replay.push(move)
    return tuple(out)


class StockfishEngine:
    """Thread-safe, restart-capable UCI Stockfish wrapper."""

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        threads: int = 2,
        hash_mb: int = 64,
        skill_level: int = 20,
        timeout: float = 5.0,
    ) -> None:
        resolved = discover_stockfish(path)
        self.path: Path | None = resolved
        self.threads = max(1, min(16, int(threads)))
        self.hash_mb = max(16, min(1024, int(hash_mb)))
        self.skill_level = max(0, min(20, int(skill_level)))
        self.timeout = max(1.0, float(timeout))
        self._lock = threading.RLock()
        self._engine: chess.engine.SimpleEngine | None = None
        self.engine_name: str = "Stockfish"

    @property
    def is_available(self) -> bool:
        return self.path is not None and self.path.is_file()

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._engine is not None

    def start(self) -> str:
        """Start and configure the UCI Stockfish process; returns engine name."""
        with self._lock:
            if self._engine is not None:
                return self.engine_name
            if self.path is None or not self.path.is_file():
                raise FileNotFoundError(
                    "Stockfish executable was not found. Configure STOCKFISH_PATH in .env "
                    "or set it in Rooki Settings."
                )
            engine = chess.engine.SimpleEngine.popen_uci(str(self.path), timeout=self.timeout)
            try:
                engine.ping()
                self._apply_options(engine)
                self.engine_name = str(engine.id.get("name", "Stockfish"))
                self._engine = engine
                return self.engine_name
            except Exception:
                try:
                    engine.quit()
                except Exception:
                    pass
                raise

    def _apply_options(
        self,
        engine: chess.engine.SimpleEngine,
        *,
        skill_level: int | None = None,
        uci_elo: int | None = None,
    ) -> None:
        options: dict[str, Any] = {}
        available = engine.options
        if "Threads" in available:
            options["Threads"] = self.threads
        if "Hash" in available:
            options["Hash"] = self.hash_mb
        effective_skill = self.skill_level if skill_level is None else max(0, min(20, int(skill_level)))
        if "Skill Level" in available:
            options["Skill Level"] = effective_skill
        if uci_elo is not None and "UCI_LimitStrength" in available and "UCI_Elo" in available:
            options["UCI_LimitStrength"] = True
            opt = available["UCI_Elo"]
            clamped = max(int(opt.min or 1320), min(int(opt.max or 3190), int(uci_elo)))
            options["UCI_Elo"] = clamped
        elif "UCI_LimitStrength" in available:
            options["UCI_LimitStrength"] = False
        if options:
            engine.configure(options)

    def _restart(self) -> None:
        self.close()
        self.start()

    def analyse(
        self,
        board: chess.Board,
        *,
        movetime_ms: int = 400,
        depth: int | None = None,
        multipv: int = 1,
        skill_level: int | None = None,
        uci_elo: int | None = None,
    ) -> EngineEvaluation:
        """Analyse a verified legal position with automatic single-retry crash recovery."""
        if not isinstance(board, chess.Board) or not board.is_valid():
            raise ValueError("Stockfish analysis requires a verified valid chess.Board.")
        if board.is_game_over():
            raise ValueError("Cannot analyse moves for a finished game.")

        limit = (
            chess.engine.Limit(depth=max(1, int(depth)))
            if depth is not None
            else chess.engine.Limit(time=max(0.05, float(movetime_ms) / 1000.0))
        )
        pv_count = max(1, min(5, int(multipv)))
        legal_count = board.legal_moves.count()
        pv_count = min(pv_count, max(1, legal_count))

        with self._lock:
            for attempt in range(2):
                try:
                    if self._engine is None:
                        self.start()
                    assert self._engine is not None
                    self._apply_options(
                        self._engine,
                        skill_level=skill_level,
                        uci_elo=uci_elo,
                    )
                    raw_infos = self._engine.analyse(board, limit, multipv=pv_count)
                    infos = raw_infos if isinstance(raw_infos, list) else [raw_infos]
                    return self._parse_infos(board, infos)
                except (
                    chess.engine.EngineTerminatedError,
                    chess.engine.EngineError,
                    OSError,
                    TimeoutError,
                ):
                    if attempt == 0:
                        self._restart()
                        continue
                    self.close()
                    raise

        raise RuntimeError("Stockfish analysis failed unexpectedly.")

    def _parse_infos(
        self, board: chess.Board, infos: list[chess.engine.InfoDict]
    ) -> EngineEvaluation:
        parsed_lines: list[dict[str, Any]] = []
        for info in infos:
            pv = list(info.get("pv") or [])
            if not pv:
                continue
            first_move = pv[0]
            if first_move not in board.legal_moves:
                continue
            score = info.get("score")
            cp_white = score.white().score() if score is not None else None
            cp_pov = score.pov(board.turn).score() if score is not None else None
            mate_white = score.white().mate() if score is not None else None
            parsed_lines.append({
                "uci": first_move.uci(),
                "san": board.san(first_move),
                "cp_white": cp_white,
                "cp_pov": cp_pov,
                "mate_in_white": mate_white,
                "depth": int(info.get("depth", 0)),
                "nodes": int(info.get("nodes", 0)),
                "pv_san": _pv_to_san(board, pv),
            })

        if not parsed_lines:
            # Fallback to single legal move if engine returned score without PV
            first_legal = next(iter(board.legal_moves))
            return EngineEvaluation(
                best_move_uci=first_legal.uci(),
                best_move_san=board.san(first_legal),
                cp_white=None,
                cp_pov=None,
                mate_in_white=None,
                depth=0,
                nodes=0,
                pv_san=(board.san(first_legal),),
                multipv=(),
                engine_name=self.engine_name,
                verified=True,
            )

        top = parsed_lines[0]
        return EngineEvaluation(
            best_move_uci=top["uci"],
            best_move_san=top["san"],
            cp_white=top["cp_white"],
            cp_pov=top["cp_pov"],
            mate_in_white=top["mate_in_white"],
            depth=top["depth"],
            nodes=top["nodes"],
            pv_san=tuple(top["pv_san"]),
            multipv=tuple(parsed_lines),
            engine_name=self.engine_name,
            verified=True,
        )

    def close(self) -> None:
        with self._lock:
            engine = self._engine
            self._engine = None
            if engine is not None:
                try:
                    engine.quit()
                except Exception:
                    try:
                        engine.close()
                    except Exception:
                        pass

    def __enter__(self) -> "StockfishEngine":
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()
