"""Position validation and legal-move helpers built on python-chess."""
from __future__ import annotations

import chess


def board_from_recognition(pieces: dict[str, str], turn: str = "white") -> chess.Board:
    """Build a board from {algebraic_square: FEN piece symbol} predictions.

    Unknown ('?') or empty ('.') squares are ignored. A position must contain
    exactly one king per side and pass python-chess validity checks.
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
    status = board.status()
    if status != chess.STATUS_VALID:
        raise ValueError(f"Recognized position is not a valid chess position (status={status}).")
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
