"""Rooki's intentionally imperfect beginner chess policy."""
from __future__ import annotations
import random
import chess

PIECE_VALUES = {
    chess.PAWN: 1.0, chess.KNIGHT: 3.0, chess.BISHOP: 3.1,
    chess.ROOK: 5.0, chess.QUEEN: 9.0, chess.KING: 0.0,
}

class BeginnerBrain:
    """A legal but deliberately limited policy; not a strong chess engine."""
    def __init__(self, seed: int | None = None, randomness: float = 1.35, memory=None):
        self.rng = random.Random(seed)
        self.memory = memory
        risk_tolerance = memory.get_profile("risk_tolerance", 1.0) if memory else 1.0
        self.randomness = randomness * risk_tolerance

    def choose_move(self, board: chess.Board) -> chess.Move:
        legal = list(board.legal_moves)
        if not legal:
            raise ValueError("No legal moves available")
        # Personality/randomness must never override a forced mate in one.
        for move in legal:
            board.push(move)
            try:
                if board.is_checkmate():
                    return move
            finally:
                board.pop()

        scored = [(self._score(board, move), move) for move in legal]
        scored.sort(key=lambda x: x[0], reverse=True)
        candidates = scored[:min(6, len(scored))]
        # Weighted sampling keeps her imperfect and a little unpredictable.
        top = candidates[0][0]
        weights = [max(0.08, 1.0 + (score - top) / 2.2) for score, _ in candidates]
        return self.rng.choices([m for _, m in candidates], weights=weights, k=1)[0]

    def _score(self, board: chess.Board, move: chess.Move) -> float:
        score = self.rng.uniform(-self.randomness, self.randomness)
        piece = board.piece_at(move.from_square)
        if piece is None:
            return score

        captured = board.piece_at(move.to_square)
        if board.is_en_passant(move):
            captured = chess.Piece(chess.PAWN, not board.turn)
        if captured:
            score += PIECE_VALUES[captured.piece_type] * 0.72

        is_castling = board.is_castling(move)
        board.push(move)
        try:
            if board.is_checkmate():
                score += 100
            elif board.is_check():
                score += 0.65

            # A small, beginner-level preference for central activity.
            f, r = chess.square_file(move.to_square), chess.square_rank(move.to_square)
            center_distance = abs(f - 3.5) + abs(r - 3.5)
            score += max(0, 1.2 - center_distance * 0.22)

            home_rank = 0 if piece.color == chess.WHITE else 7
            if piece.piece_type in (chess.KNIGHT, chess.BISHOP):
                if chess.square_rank(move.from_square) == home_rank:
                    score += 0.3
            if is_castling:
                score += 0.55
        finally:
            board.pop()
        return score
