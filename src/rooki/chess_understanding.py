"""Structured chess understanding: openings, tactics, hanging pieces, and human explanations."""
from __future__ import annotations

from dataclasses import dataclass

import chess

from .stockfish_engine import EngineEvaluation

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,
}

PIECE_NAMES = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}


@dataclass(frozen=True)
class OpeningInfo:
    eco: str
    name: str
    ply: int


# Curated local ECO opening prefixes (UCI move sequences from standard start).
_OPENING_BOOK: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("e2e4",), "B00", "King's Pawn Opening"),
    (("e2e4", "e7e5"), "C20", "Open Game"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "f1b5"), "C60", "Ruy Lopez"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6"), "C70", "Ruy Lopez: Morphy Defense"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "g8f6"), "C65", "Ruy Lopez: Berlin Defense"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "f1c4"), "C50", "Italian Game"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"), "C50", "Italian Game: Giuoco Piano"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6"), "C55", "Italian Game: Two Knights Defense"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6", "f3g5"), "C57", "Two Knights: Fried Liver Attack"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "d2d4"), "C44", "Scotch Game"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "b1c3", "g8f6"), "C47", "Four Knights Game"),
    (("e2e4", "e7e5", "g1f3", "g8f6"), "C42", "Petrov's Defense"),
    (("e2e4", "e7e5", "g1f3", "d7d6"), "C41", "Philidor Defense"),
    (("e2e4", "e7e5", "f2f4"), "C30", "King's Gambit"),
    (("e2e4", "e7e5", "b1c3"), "C25", "Vienna Game"),
    (("e2e4", "e7e5", "f1c4"), "C23", "Bishop's Opening"),
    (("e2e4", "e7e5", "d1h5"), "C20", "Wayward Queen Attack"),
    (("e2e4", "c7c5"), "B20", "Sicilian Defense"),
    (("e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3", "a7a6"), "B90", "Sicilian Defense: Najdorf"),
    (("e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3", "g7g6"), "B70", "Sicilian Defense: Dragon"),
    (("e2e4", "c7c5", "c2c3"), "B22", "Sicilian Defense: Alapin"),
    (("e2e4", "c7c5", "b1c3"), "B23", "Sicilian Defense: Closed"),
    (("e2e4", "c7c5", "g1f3", "b8c6", "f1b5"), "B30", "Sicilian Defense: Rossolimo"),
    (("e2e4", "e7e6"), "C00", "French Defense"),
    (("e2e4", "e7e6", "d2d4", "d7d5", "e4e5"), "C02", "French Defense: Advance"),
    (("e2e4", "e7e6", "d2d4", "d7d5", "e4d5"), "C01", "French Defense: Exchange"),
    (("e2e4", "c7c6"), "B10", "Caro-Kann Defense"),
    (("e2e4", "c7c6", "d2d4", "d7d5", "e4e5"), "B12", "Caro-Kann Defense: Advance"),
    (("e2e4", "d7d5"), "B01", "Scandinavian Defense"),
    (("e2e4", "d7d6", "d2d4", "g8f6"), "B07", "Pirc Defense"),
    (("e2e4", "g7g6"), "B06", "Modern Defense"),
    (("e2e4", "g8f6"), "B02", "Alekhine's Defense"),
    (("d2d4",), "A40", "Queen's Pawn Opening"),
    (("d2d4", "d7d5"), "D00", "Closed Game"),
    (("d2d4", "d7d5", "c2c4"), "D06", "Queen's Gambit"),
    (("d2d4", "d7d5", "c2c4", "d5c4"), "D20", "Queen's Gambit Accepted"),
    (("d2d4", "d7d5", "c2c4", "e7e6"), "D30", "Queen's Gambit Declined"),
    (("d2d4", "d7d5", "c2c4", "c7c6"), "D10", "Slav Defense"),
    (("d2d4", "d7d5", "c1f4"), "D02", "London System"),
    (("d2d4", "g8f6", "c1f4"), "A45", "London System"),
    (("d2d4", "g8f6", "c2c4", "g7g6", "b1c3", "f8g7"), "E60", "King's Indian Defense"),
    (("d2d4", "g8f6", "c2c4", "g7g6", "b1c3", "d7d5"), "D80", "Grünfeld Defense"),
    (("d2d4", "g8f6", "c2c4", "e7e6", "b1c3", "f8b4"), "E20", "Nimzo-Indian Defense"),
    (("d2d4", "g8f6", "c2c4", "e7e6", "g1f3", "b7b6"), "E12", "Queen's Indian Defense"),
    (("d2d4", "g8f6", "c2c4", "c7c5"), "A56", "Benoni Defense"),
    (("d2d4", "g8f6", "c2c4", "e7e6", "g2g3"), "E00", "Catalan Opening"),
    (("d2d4", "f7f5"), "A80", "Dutch Defense"),
    (("c2c4",), "A10", "English Opening"),
    (("c2c4", "e7e5"), "A20", "English Opening: Reversed Sicilian"),
    (("c2c4", "c7c5"), "A30", "English Opening: Symmetrical"),
    (("g1f3",), "A04", "Réti Opening"),
    (("f2f4",), "A02", "Bird's Opening"),
    (("b2b3",), "A01", "Nimzo-Larsen Attack"),
)


def detect_opening(board: chess.Board) -> OpeningInfo | None:
    """Identify the deepest matching named opening from verified move history."""
    if not board.move_stack:
        return None
    if board.root().board_fen() != chess.STARTING_BOARD_FEN:
        return None
    played = tuple(move.uci() for move in board.move_stack)
    best: OpeningInfo | None = None
    for seq, eco, name in _OPENING_BOOK:
        if len(played) >= len(seq) and played[: len(seq)] == seq:
            if best is None or len(seq) > best.ply:
                best = OpeningInfo(eco=eco, name=name, ply=len(seq))
    return best


@dataclass(frozen=True)
class PositionFacts:
    """Structured chess facts derived strictly from a verified python-chess Board."""

    material_white_pawns: int
    phase: str
    in_check: bool
    is_checkmate: bool
    is_stalemate: bool
    hanging_white: tuple[str, ...]
    hanging_black: tuple[str, ...]
    pinned_squares: tuple[str, ...]
    passed_pawns_white: tuple[str, ...]
    passed_pawns_black: tuple[str, ...]
    open_files: tuple[str, ...]
    center_control_white: int
    center_control_black: int
    opening: OpeningInfo | None


def _is_passed_pawn(board: chess.Board, square: int, color: bool) -> bool:
    file_idx = chess.square_file(square)
    rank_idx = chess.square_rank(square)
    enemy_pawns = board.pieces(chess.PAWN, not color)
    for ep in enemy_pawns:
        ef = chess.square_file(ep)
        er = chess.square_rank(ep)
        if abs(ef - file_idx) <= 1:
            if color == chess.WHITE and er > rank_idx:
                return False
            if color == chess.BLACK and er < rank_idx:
                return False
    return True


def _hanging_pieces(board: chess.Board, color: bool) -> tuple[str, ...]:
    """Return squares with non-king pieces that are attacked and undefended (or hit by a lesser piece)."""
    hanging: list[str] = []
    for sq, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type == chess.KING:
            continue
        attackers = board.attackers(not color, sq)
        if not attackers:
            continue
        defenders = board.attackers(color, sq)
        if not defenders:
            hanging.append(chess.square_name(sq))
            continue
        min_attacker = min(
            PIECE_VALUES[board.piece_at(att).piece_type]
            for att in attackers
            if board.piece_at(att) is not None
        )
        if min_attacker < PIECE_VALUES[piece.piece_type]:
            hanging.append(chess.square_name(sq))
    return tuple(sorted(hanging))


def analyze_position_facts(board: chess.Board) -> PositionFacts:
    """Extract verified tactical and positional facts from `board`."""
    white_mat = 0
    black_mat = 0
    non_pawn_mat = 0
    for piece in board.piece_map().values():
        if piece.piece_type == chess.KING:
            continue
        val = PIECE_VALUES[piece.piece_type]
        if piece.color == chess.WHITE:
            white_mat += val
        else:
            black_mat += val
        if piece.piece_type != chess.PAWN:
            non_pawn_mat += val

    if board.fullmove_number <= 10 and non_pawn_mat >= 44:
        phase = "opening"
    elif non_pawn_mat <= 22:
        phase = "endgame"
    else:
        phase = "middlegame"

    pinned: list[str] = []
    for color in (chess.WHITE, chess.BLACK):
        for sq, piece in board.piece_map().items():
            if piece.color == color and piece.piece_type != chess.KING:
                if board.is_pinned(color, sq):
                    pinned.append(chess.square_name(sq))

    passed_w = tuple(
        sorted(
            chess.square_name(sq)
            for sq in board.pieces(chess.PAWN, chess.WHITE)
            if _is_passed_pawn(board, sq, chess.WHITE)
        )
    )
    passed_b = tuple(
        sorted(
            chess.square_name(sq)
            for sq in board.pieces(chess.PAWN, chess.BLACK)
            if _is_passed_pawn(board, sq, chess.BLACK)
        )
    )

    open_files: list[str] = []
    all_pawns = board.pieces(chess.PAWN, chess.WHITE) | board.pieces(chess.PAWN, chess.BLACK)
    for file_idx in range(8):
        if not any(chess.square_file(sq) == file_idx for sq in all_pawns):
            open_files.append(chr(ord("a") + file_idx))

    center_squares = (chess.D4, chess.E4, chess.D5, chess.E5)
    cw = sum(1 for sq in center_squares if board.is_attacked_by(chess.WHITE, sq))
    cb = sum(1 for sq in center_squares if board.is_attacked_by(chess.BLACK, sq))

    return PositionFacts(
        material_white_pawns=white_mat - black_mat,
        phase=phase,
        in_check=board.is_check(),
        is_checkmate=board.is_checkmate(),
        is_stalemate=board.is_stalemate(),
        hanging_white=_hanging_pieces(board, chess.WHITE),
        hanging_black=_hanging_pieces(board, chess.BLACK),
        pinned_squares=tuple(sorted(pinned)),
        passed_pawns_white=passed_w,
        passed_pawns_black=passed_b,
        open_files=tuple(open_files),
        center_control_white=cw,
        center_control_black=cb,
        opening=detect_opening(board),
    )


def detect_move_tactics(board_before: chess.Board, move: chess.Move) -> list[str]:
    """Identify verified tactical and positional themes produced by `move`."""
    if move not in board_before.legal_moves:
        raise ValueError(f"Cannot inspect illegal move {move.uci()}.")
    tags: list[str] = []
    mover_color = board_before.turn
    moved_piece = board_before.piece_at(move.from_square)
    captured_piece = (
        chess.Piece(chess.PAWN, not mover_color)
        if board_before.is_en_passant(move)
        else board_before.piece_at(move.to_square)
    )

    after = board_before.copy(stack=False)
    after.push(move)

    if after.is_checkmate():
        tags.append("checkmate")
    elif after.is_check():
        tags.append("check")
    if board_before.is_castling(move):
        tags.append("castling")
    if move.promotion is not None:
        tags.append(f"promotion_{PIECE_NAMES[move.promotion]}")
    if captured_piece is not None:
        tags.append(f"captures_{PIECE_NAMES[captured_piece.piece_type]}")
        if not board_before.is_attacked_by(not mover_color, move.to_square):
            tags.append("free_piece")

    # Fork detection: moved piece attacks >=2 enemy pieces worth >=3 (or king + piece)
    if moved_piece is not None:
        attacked_targets = []
        for target_sq in after.attacks(move.to_square):
            target = after.piece_at(target_sq)
            if target is not None and target.color != mover_color:
                if target.piece_type == chess.KING or PIECE_VALUES[target.piece_type] >= max(
                    3, PIECE_VALUES[moved_piece.piece_type]
                ):
                    attacked_targets.append(target)
        if len(attacked_targets) >= 2:
            tags.append("fork")

        # Development of a minor piece from its starting rank
        home_rank = 0 if mover_color == chess.WHITE else 7
        if (
            moved_piece.piece_type in (chess.KNIGHT, chess.BISHOP)
            and chess.square_rank(move.from_square) == home_rank
        ):
            tags.append("development")

        # Central pawn or piece push
        if move.to_square in (chess.D4, chess.E4, chess.D5, chess.E5):
            tags.append("center_control")

        # Newly created pin on an enemy piece
        before_pins = {
            sq for sq, p in board_before.piece_map().items()
            if p.color != mover_color and board_before.is_pinned(not mover_color, sq)
        }
        after_pins = {
            sq for sq, p in after.piece_map().items()
            if p.color != mover_color and after.is_pinned(not mover_color, sq)
        }
        if after_pins - before_pins:
            tags.append("pin")

    return tags


def explain_move_human(
    board_before: chess.Board,
    move: chess.Move,
    *,
    eval_info: EngineEvaluation | None = None,
) -> str:
    """Produce a concise, verified plain-English explanation of `move`."""
    san = board_before.san(move)
    tags = detect_move_tactics(board_before, move)
    moved_piece = board_before.piece_at(move.from_square)
    piece_name = PIECE_NAMES[moved_piece.piece_type] if moved_piece else "piece"
    dest = chess.square_name(move.to_square)

    reasons: list[str] = []
    if "checkmate" in tags:
        reasons.append("delivers checkmate")
    else:
        if "fork" in tags:
            reasons.append("creates a fork attacking multiple key targets")
        if "pin" in tags:
            reasons.append("pins an enemy piece")
        if "castling" in tags:
            reasons.append("tucks the king into safety and activates the rook")
        if any(t.startswith("promotion_") for t in tags):
            promo = next(t.split("_", 1)[1] for t in tags if t.startswith("promotion_"))
            reasons.append(f"promotes to a {promo}")
        if "free_piece" in tags:
            cap = next((t.split("_", 1)[1] for t in tags if t.startswith("captures_")), "piece")
            reasons.append(f"wins an undefended {cap} on {dest}")
        elif any(t.startswith("captures_") for t in tags):
            cap = next(t.split("_", 1)[1] for t in tags if t.startswith("captures_"))
            reasons.append(f"captures the {cap} on {dest}")
        if "check" in tags:
            reasons.append("puts the king in check")
        if "development" in tags and not reasons:
            reasons.append(f"develops the {piece_name} toward active squares")
        if "center_control" in tags and len(reasons) < 2:
            reasons.append("fights for the center")

    if not reasons:
        reasons.append(f"improves the {piece_name}'s placement on {dest}")

    sentence = f"{san}: " + ", ".join(reasons) + "."
    if eval_info is not None and eval_info.verified:
        sentence += f" ({eval_info.formatted_eval})"
    return sentence


@dataclass(frozen=True)
class MoveStory:
    """Rich, 100% board-verified narrative breakdown of a single legal move."""

    san: str
    uci: str
    mover_side: str
    moved_piece: str
    from_square: str
    to_square: str
    captured_piece: str | None
    promotion_piece: str | None
    is_checkmate: bool
    is_stalemate: bool
    is_check: bool
    is_castling: bool
    phase: str
    material_white_pawns: int
    opening_name: str
    tactics: tuple[str, ...]
    fork_targets: tuple[str, ...]
    hung_own_piece: str | None
    threatened_enemy_piece: str | None
    eval_delta_mover_pawns: float | None
    headline: str


def _describe_highest_hanging(board: chess.Board, color: bool, *, min_value: int = 3) -> str | None:
    """Return e.g. 'queen on d5' for the highest-value hanging piece of `color`, or None."""
    best_val = 0
    best_desc: str | None = None
    for sq_name in _hanging_pieces(board, color):
        sq = chess.parse_square(sq_name)
        piece = board.piece_at(sq)
        if piece is None:
            continue
        val = PIECE_VALUES[piece.piece_type]
        if val >= min_value and val > best_val:
            best_val = val
            best_desc = f"{PIECE_NAMES[piece.piece_type]} on {sq_name}"
    return best_desc


def analyze_move_story(
    board_before: chess.Board,
    move: chess.Move,
    *,
    eval_before_white_pawns: float | None = None,
    eval_after_white_pawns: float | None = None,
) -> MoveStory:
    """Read the verified board before & after `move` to extract accurate commentary story beats."""
    if move not in board_before.legal_moves:
        raise ValueError(f"Cannot analyze illegal move {move.uci()}.")

    mover_color = board_before.turn
    mover_side = "White" if mover_color == chess.WHITE else "Black"
    san = board_before.san(move)
    moved_p = board_before.piece_at(move.from_square)
    moved_name = PIECE_NAMES[moved_p.piece_type] if moved_p else "piece"
    cap_p = (
        chess.Piece(chess.PAWN, not mover_color)
        if board_before.is_en_passant(move)
        else board_before.piece_at(move.to_square)
    )
    captured_name = PIECE_NAMES[cap_p.piece_type] if cap_p is not None else None
    promo_name = PIECE_NAMES[move.promotion] if move.promotion is not None else None
    is_castle = board_before.is_castling(move)

    tags = list(detect_move_tactics(board_before, move))
    after = board_before.copy(stack=True)
    after.push(move)
    facts_after = analyze_position_facts(after)

    # Named fork targets (e.g. ("king", "rook"))
    fork_targets: list[str] = []
    if moved_p is not None:
        for target_sq in after.attacks(move.to_square):
            target = after.piece_at(target_sq)
            if target is not None and target.color != mover_color:
                if target.piece_type == chess.KING or PIECE_VALUES[target.piece_type] >= max(
                    3, PIECE_VALUES[moved_p.piece_type]
                ):
                    fork_targets.append(f"{PIECE_NAMES[target.piece_type]} on {chess.square_name(target_sq)}")

    # Discovered check (including double check): another friendly piece besides the mover gives check
    if after.is_check():
        if any(chk_sq != move.to_square for chk_sq in after.checkers()):
            if "discovered_check" not in tags:
                tags.append("discovered_check")

    # Rook landing on an open file
    dest_file = chr(ord("a") + chess.square_file(move.to_square))
    if moved_p is not None and moved_p.piece_type == chess.ROOK and dest_file in facts_after.open_files:
        tags.append("rook_open_file")

    # Advancing a passed pawn
    passed_set = facts_after.passed_pawns_white if mover_color == chess.WHITE else facts_after.passed_pawns_black
    dest_name = chess.square_name(move.to_square)
    if moved_p is not None and moved_p.piece_type == chess.PAWN and dest_name in passed_set:
        tags.append("passed_pawn_push")

    # Queen trade detection
    if moved_p is not None and moved_p.piece_type == chess.QUEEN and captured_name == "queen":
        tags.append("queen_trade")

    # Did mover just leave their OWN valuable piece hanging at a net material loss?
    cap_val = PIECE_VALUES[cap_p.piece_type] if cap_p is not None else 0
    hung_before = set(_hanging_pieces(board_before, mover_color))
    hung_after_all = _hanging_pieces(after, mover_color)
    newly_hung_own: str | None = None
    best_hung_val = 0
    for sq_name in hung_after_all:
        sq = chess.parse_square(sq_name)
        p = after.piece_at(sq)
        if p is None:
            continue
        val = PIECE_VALUES[p.piece_type]
        # Equal or winning capture on move.to_square (e.g. Qxd5 trading queens) is a trade, not a blunder!
        if sq == move.to_square and cap_val >= val:
            continue
        if (sq == move.to_square or sq_name not in hung_before) and val >= 3 and val > best_hung_val:
            best_hung_val = val
            newly_hung_own = f"{PIECE_NAMES[p.piece_type]} on {sq_name}"
    if newly_hung_own is not None and best_hung_val >= 5 and not after.is_checkmate():
        tags.append("hung_major_piece")

    # Direct threat against an undefended enemy piece
    threatened_enemy = _describe_highest_hanging(after, not mover_color, min_value=3)

    # Eval delta from mover's perspective
    eval_delta_mover: float | None = None
    if eval_before_white_pawns is not None and eval_after_white_pawns is not None:
        raw_delta = float(eval_after_white_pawns) - float(eval_before_white_pawns)
        eval_delta_mover = round(raw_delta if mover_color == chess.WHITE else -raw_delta, 2)
        if eval_delta_mover <= -2.2:
            tags.append("eval_blunder")
        elif eval_delta_mover >= 2.2:
            tags.append("eval_brilliant")

    # Pick single clearest headline story beat
    if after.is_checkmate():
        headline = "checkmate"
    elif after.is_stalemate():
        headline = "stalemate"
    elif "eval_blunder" in tags or (newly_hung_own is not None and best_hung_val >= 5):
        headline = "blunder"
    elif "fork" in tags and len(fork_targets) >= 2:
        headline = "fork"
    elif "discovered_check" in tags:
        headline = "discovered_check"
    elif promo_name is not None:
        headline = "promotion"
    elif "free_piece" in tags:
        headline = "free_piece"
    elif "queen_trade" in tags:
        headline = "queen_trade"
    elif "pin" in tags:
        headline = "pin"
    elif is_castle:
        headline = "castling"
    elif after.is_check():
        headline = "check"
    elif captured_name is not None:
        headline = "capture"
    elif "passed_pawn_push" in tags:
        headline = "passed_pawn"
    elif "rook_open_file" in tags:
        headline = "rook_open_file"
    elif "development" in tags:
        headline = "development"
    else:
        headline = "quiet"

    opening_name = facts_after.opening.name if facts_after.opening is not None else ""

    return MoveStory(
        san=san,
        uci=move.uci(),
        mover_side=mover_side,
        moved_piece=moved_name,
        from_square=chess.square_name(move.from_square),
        to_square=dest_name,
        captured_piece=captured_name,
        promotion_piece=promo_name,
        is_checkmate=after.is_checkmate(),
        is_stalemate=after.is_stalemate(),
        is_check=after.is_check(),
        is_castling=is_castle,
        phase=facts_after.phase,
        material_white_pawns=facts_after.material_white_pawns,
        opening_name=opening_name,
        tactics=tuple(tags),
        fork_targets=tuple(fork_targets[:3]),
        hung_own_piece=newly_hung_own,
        threatened_enemy_piece=threatened_enemy,
        eval_delta_mover_pawns=eval_delta_mover,
        headline=headline,
    )
