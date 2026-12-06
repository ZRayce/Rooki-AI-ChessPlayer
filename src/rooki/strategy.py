"""A stronger, bounded alpha-beta chess policy for Rooki."""
from __future__ import annotations

import random
from dataclasses import dataclass

import chess

VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 335,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}
MATE_SCORE = 100_000


@dataclass(frozen=True)
class MoveAnalysis:
    """Search-based comparison of a played move against the best candidate."""

    best_move_uci: str
    played_move_uci: str
    best_score: float
    played_score: float
    centipawn_loss: float
    severity: str


class StrategicBrain:
    """Material/positional evaluator with alpha-beta lookahead.

    This is a lightweight local policy, not a replacement for Stockfish. Search
    depth is measured in plies; depth 2 is deliberately conservative for live
    screen play.
    """

    def __init__(self, depth: int = 2, seed: int | None = None) -> None:
        if not 1 <= int(depth) <= 4:
            raise ValueError("Search depth must be between 1 and 4.")
        self.depth = int(depth)
        self.rng = random.Random(seed)
        self.nodes = 0

    def choose_move(self, board: chess.Board) -> chess.Move:
        legal = list(board.legal_moves)
        if not legal:
            raise ValueError("No legal moves available")
        self.nodes = 0
        ordered = sorted(legal, key=lambda move: self._move_order(board, move), reverse=True)
        best_score = -float("inf")
        best_moves: list[chess.Move] = []
        alpha, beta = -float("inf"), float("inf")
        for move in ordered:
            board.push(move)
            try:
                score = -self._search(board, self.depth - 1, -beta, -alpha, 1)
            finally:
                board.pop()
            if score > best_score:
                best_score, best_moves = score, [move]
            elif score == best_score:
                best_moves.append(move)
            alpha = max(alpha, score)
        return self.rng.choice(best_moves)

    def analyze_move(
        self, board: chess.Board, move: chess.Move, *,
        inaccuracy_cp: float = 75.0, mistake_cp: float = 150.0,
        blunder_cp: float = 300.0,
    ) -> MoveAnalysis:
        """Compare a legal move with the best searched move without changing the board.

        Scores are from the current side-to-move perspective. The labels are
        practical coaching thresholds, not engine-grade centipawn truth.
        """
        if move not in board.legal_moves:
            raise ValueError("Cannot analyze a move that is not legal in this position.")
        thresholds = (inaccuracy_cp, mistake_cp, blunder_cp)
        if any(value < 0 for value in thresholds) or not (
            inaccuracy_cp <= mistake_cp <= blunder_cp
        ):
            raise ValueError("Move-loss thresholds must be non-negative and ordered.")

        self.nodes = 0
        best_move: chess.Move | None = None
        best_score = -float("inf")
        played_score: float | None = None
        for candidate in list(board.legal_moves):
            board.push(candidate)
            try:
                score = -self._search(
                    board, self.depth - 1, -float("inf"), float("inf"), 1
                )
            finally:
                board.pop()
            if score > best_score:
                best_score, best_move = score, candidate
            if candidate == move:
                played_score = score

        if best_move is None or played_score is None:
            raise RuntimeError("Move analysis could not evaluate the legal position.")
        loss = max(0.0, best_score - played_score)
        if loss >= blunder_cp:
            severity = "blunder"
        elif loss >= mistake_cp:
            severity = "mistake"
        elif loss >= inaccuracy_cp:
            severity = "inaccuracy"
        else:
            severity = "best" if move == best_move else "acceptable"
        return MoveAnalysis(
            best_move_uci=best_move.uci(),
            played_move_uci=move.uci(),
            best_score=best_score,
            played_score=played_score,
            centipawn_loss=loss,
            severity=severity,
        )

    def _search(self, board: chess.Board, depth: int, alpha: float,
                beta: float, ply: int) -> float:
        self.nodes += 1
        if board.is_checkmate():
            return -MATE_SCORE + ply
        if self._is_draw(board):
            return 0
        if depth <= 0:
            return self._quiescence(board, alpha, beta, ply, remaining=6)

        moves = sorted(
            board.legal_moves,
            key=lambda move: self._move_order(board, move),
            reverse=True,
        )
        if not moves:
            return 0
        value = -float("inf")
        for move in moves:
            board.push(move)
            try:
                score = -self._search(board, depth - 1, -beta, -alpha, ply + 1)
            finally:
                board.pop()
            value = max(value, score)
            alpha = max(alpha, value)
            if alpha >= beta:
                break
        return value

    def _quiescence(self, board: chess.Board, alpha: float, beta: float,
                    ply: int, remaining: int) -> float:
        """Extend tactical captures and check evasions beyond the nominal horizon."""
        self.nodes += 1
        if board.is_checkmate():
            return -MATE_SCORE + ply
        if self._is_draw(board):
            return 0
        in_check = board.is_check()
        stand_pat = 0.0 if in_check else self._evaluate(board)
        if remaining <= 0:
            if not in_check:
                return stand_pat
            # A checked side cannot "stand pat". Even at the quiescence cap,
            # search every legal evasion one ply before evaluating the result.
            evasions = list(board.legal_moves)
            if not evasions:
                return -MATE_SCORE + ply
            best = -float("inf")
            for move in evasions:
                board.push(move)
                try:
                    if board.is_checkmate():
                        score = MATE_SCORE - ply - 1
                    elif self._is_draw(board):
                        score = 0
                    else:
                        score = -self._evaluate(board)
                finally:
                    board.pop()
                best = max(best, score)
            return best
        if not in_check:
            if stand_pat >= beta:
                return stand_pat
            alpha = max(alpha, stand_pat)
            moves = [
                move for move in board.legal_moves
                if board.is_capture(move) or move.promotion is not None
            ]
        else:
            moves = list(board.legal_moves)
            if not moves:
                return -MATE_SCORE + ply
        moves.sort(key=lambda move: self._move_order(board, move), reverse=True)
        value = -float("inf") if in_check else stand_pat
        for move in moves:
            board.push(move)
            try:
                score = -self._quiescence(
                    board, -beta, -alpha, ply + 1, remaining - 1
                )
            finally:
                board.pop()
            value = max(value, score)
            alpha = max(alpha, value)
            if alpha >= beta:
                break
        return value

    @staticmethod
    def _is_draw(board: chess.Board) -> bool:
        """Recognize automatic and claimable draw conditions during search."""
        return (
            board.is_stalemate()
            or board.is_insufficient_material()
            or board.is_seventyfive_moves()
            or board.is_fivefold_repetition()
            or board.is_fifty_moves()
            or board.is_repetition(3)
        )

    @staticmethod
    def _move_order(board: chess.Board, move: chess.Move) -> int:
        score = 0
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            if board.is_en_passant(move):
                victim_value = VALUES[chess.PAWN]
            else:
                victim_value = VALUES[victim.piece_type] if victim else 0
            attacker = board.piece_at(move.from_square)
            attacker_value = VALUES[attacker.piece_type] if attacker else 0
            score += 10_000 + victim_value - attacker_value // 10
        if move.promotion:
            score += 8_000 + VALUES[move.promotion]
        if board.gives_check(move):
            score += 500
        return score

    @staticmethod
    def _evaluate(board: chess.Board) -> float:
        """Return centipawns from the side-to-move perspective."""
        white_score = 0.0
        for square, piece in board.piece_map().items():
            sign = 1 if piece.color == chess.WHITE else -1
            file_index, rank_index = chess.square_file(square), chess.square_rank(square)
            relative_rank = rank_index if piece.color == chess.WHITE else 7 - rank_index
            center = 3.5 - (abs(file_index - 3.5) + abs(rank_index - 3.5)) / 2
            value = float(VALUES[piece.piece_type])
            if piece.piece_type in (chess.KNIGHT, chess.BISHOP):
                value += center * 9
            elif piece.piece_type == chess.PAWN:
                value += relative_rank * 7
                if file_index in (3, 4):
                    value += 8
            elif piece.piece_type == chess.QUEEN:
                value += center * 2
            white_score += sign * value

        for color in (chess.WHITE, chess.BLACK):
            sign = 1 if color == chess.WHITE else -1
            king = board.king(color)
            if king is None:
                continue
            king_file = chess.square_file(king)
            king_rank = chess.square_rank(king)
            home_rank = 0 if color == chess.WHITE else 7
            if king_rank == home_rank and king_file in (2, 6):
                white_score += sign * 35
            elif king_rank == home_rank and king_file == 4 and board.fullmove_number < 15:
                white_score += sign * 10
            if board.is_attacked_by(not color, king):
                white_score -= sign * 30
            if board.has_castling_rights(color):
                white_score += sign * 12

        return white_score if board.turn == chess.WHITE else -white_score
