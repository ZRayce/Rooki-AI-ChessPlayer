"""Position validation and legal-move helpers built on python-chess."""
from __future__ import annotations

import chess


_STATUS_DESCRIPTIONS: tuple[tuple[int, str], ...] = (
    (chess.STATUS_NO_WHITE_KING, "Missing white king"),
    (chess.STATUS_NO_BLACK_KING, "Missing black king"),
    (chess.STATUS_TOO_MANY_KINGS, "More than one king of the same color"),
    (chess.STATUS_TOO_MANY_WHITE_PAWNS, "More than 8 white pawns"),
    (chess.STATUS_TOO_MANY_BLACK_PAWNS, "More than 8 black pawns"),
    (chess.STATUS_PAWNS_ON_BACKRANK, "Pawn detected on rank 1 or rank 8"),
    (chess.STATUS_TOO_MANY_WHITE_PIECES, "More than 16 white pieces"),
    (chess.STATUS_TOO_MANY_BLACK_PIECES, "More than 16 black pieces"),
    (chess.STATUS_OPPOSITE_CHECK, "Side not to move is currently in check"),
    (chess.STATUS_IMPOSSIBLE_CHECK, "Impossible check geometry"),
)

_STARTING_COUNTS = {
    chess.QUEEN: 1,
    chess.ROOK: 2,
    chess.BISHOP: 2,
    chess.KNIGHT: 2,
}


def explain_position_status(board: chess.Board) -> list[str]:
    """Return human-readable validation failure reasons for a candidate board."""
    reasons: list[str] = []
    status = board.status()
    if status != chess.STATUS_VALID:
        for flag, text in _STATUS_DESCRIPTIONS:
            if status & flag:
                reasons.append(text)
        if not reasons:
            reasons.append(f"Invalid chess position (python-chess status={status})")

    # Promotion-aware piece count validation: extra queens/rooks/bishops/knights
    # beyond standard starting counts must be accounted for by missing pawns.
    for color, color_name in ((chess.WHITE, "White"), (chess.BLACK, "Black")):
        pawns = len(board.pieces(chess.PAWN, color))
        missing_pawns = max(0, 8 - pawns)
        extra_promoted = 0
        for piece_type, start_max in _STARTING_COUNTS.items():
            count = len(board.pieces(piece_type, color))
            if count > start_max:
                extra_promoted += count - start_max
        if extra_promoted > missing_pawns:
            reasons.append(
                f"{color_name} has {extra_promoted} extra promoted piece(s) "
                f"but only {missing_pawns} missing pawn(s)"
            )
    return reasons


def board_from_recognition(pieces: dict[str, str], turn: str = "white") -> chess.Board:
    """Build a verified board from {algebraic_square: FEN piece symbol} predictions.

    Unknown ('?') or empty ('.') squares are ignored. A position must contain
    exactly one king per side, obey promotion-aware piece counts, and pass
    python-chess validity checks.
    """
    if turn not in {"white", "black"}:
        raise ValueError("turn must be 'white' or 'black'")
    board = chess.Board(None)
    for square, symbol in pieces.items():
        if symbol in {".", "?"}:
            continue
        if symbol not in "pnbrqkPNBRQK":
            raise ValueError(f"Invalid piece symbol {symbol!r} at {square!r}")
        try:
            parsed = chess.parse_square(square)
        except ValueError as exc:
            raise ValueError(f"Invalid square {square!r}") from exc
        board.set_piece_at(parsed, chess.Piece.from_symbol(symbol))
    board.turn = chess.WHITE if turn == "white" else chess.BLACK
    # A static screenshot does not encode castling history. Grant castling
    # availability whenever a king and rook occupy their home squares so
    # subsequent O-O / O-O-O transitions are recognized as legal moves.
    castling_mask = 0
    if board.piece_at(chess.E1) == chess.Piece(chess.KING, chess.WHITE):
        if board.piece_at(chess.H1) == chess.Piece(chess.ROOK, chess.WHITE):
            castling_mask |= chess.BB_H1
        if board.piece_at(chess.A1) == chess.Piece(chess.ROOK, chess.WHITE):
            castling_mask |= chess.BB_A1
    if board.piece_at(chess.E8) == chess.Piece(chess.KING, chess.BLACK):
        if board.piece_at(chess.H8) == chess.Piece(chess.ROOK, chess.BLACK):
            castling_mask |= chess.BB_H8
        if board.piece_at(chess.A8) == chess.Piece(chess.ROOK, chess.BLACK):
            castling_mask |= chess.BB_A8
    board.castling_rights = castling_mask
    reasons = explain_position_status(board)
    if reasons:
        raise ValueError(
            "Recognized position failed validation: " + "; ".join(reasons)
        )
    return board


def legal_destinations(board: chess.Board, from_square: str) -> list[str]:
    """Return sorted legal destination squares for the side to move."""
    try:
        source = chess.parse_square(from_square)
    except ValueError as exc:
        raise ValueError(f"Invalid source square {from_square!r}") from exc
    piece = board.piece_at(source)
    if piece is None:
        return []
    if piece.color != board.turn:
        return []
    return sorted({
        chess.square_name(move.to_square)
        for move in board.legal_moves
        if move.from_square == source
    })


def legal_moves_from(board: chess.Board, from_square: str) -> list[str]:
    """Return SAN move strings for a selected source square."""
    source = chess.parse_square(from_square)
    return [
        board.san(move)
        for move in board.legal_moves
        if move.from_square == source
    ]
