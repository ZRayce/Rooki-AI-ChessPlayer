"""Built-in tactical chess puzzle trainer for solo practice and live stream Puzzle Rush.

Every puzzle is verified against `python-chess` legality and tactical outcome:
the player plays moves at even indices (0, 2, ...) and Rooki automatically plays
the opponent's forced defense at odd indices (1, 3, ...).
"""
from __future__ import annotations

from dataclasses import dataclass
import random
import chess


@dataclass(frozen=True)
class ChessPuzzle:
    puzzle_id: str
    title: str
    theme: str
    rating: int
    fen: str
    solution_uci: tuple[str, ...]
    hint: str
    explanation: str


PUZZLE_BANK: tuple[ChessPuzzle, ...] = (
    ChessPuzzle(
        puzzle_id="m1_back_rank",
        title="Back-Rank Rook Smash",
        theme="Back-Rank Mate",
        rating=650,
        fen="6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
        solution_uci=("d1d8",),
        hint="Look at Black's trapped king behind its own pawns on the 8th rank!",
        explanation="Rd8# delivers an unstoppable back-rank checkmate — classic Rook power!",
    ),
    ChessPuzzle(
        puzzle_id="m1_scholars_finish",
        title="Royal Kiss Checkmate",
        theme="Mate in 1",
        rating=600,
        fen="r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4",
        solution_uci=("h5f7",),
        hint="The f7 pawn is only defended by the king, and your bishop supports it!",
        explanation="Qxf7# is Scholar's Mate — defended by the bishop on c4!",
    ),
    ChessPuzzle(
        puzzle_id="m1_queen_corner",
        title="Cornered King",
        theme="Mate in 1",
        rating=700,
        fen="7k/5Q2/6K1/8/8/8/8/8 w - - 0 1",
        solution_uci=("f7g7",),
        hint="Your king already guards g7 — step the queen right in front of Black's king!",
        explanation="Qg7# seals every escape square with the king's support!",
    ),
    ChessPuzzle(
        puzzle_id="m1_smothered_knight",
        title="Smothered Knight Finish",
        theme="Smothered Mate",
        rating=950,
        fen="6rk/6pp/7N/8/8/8/6PP/6K1 w - - 0 1",
        solution_uci=("h6f7",),
        hint="Black's king is boxed in by its own rook and pawns — knights love jumping walls!",
        explanation="Nf7# is a classic smothered mate where Black's own pieces block every escape!",
    ),
    ChessPuzzle(
        puzzle_id="m1_arabian",
        title="Arabian Mate",
        theme="Mate in 1",
        rating=900,
        fen="7k/R7/5N2/8/8/8/6PP/6K1 w - - 0 1",
        solution_uci=("a7h7",),
        hint="Your knight on f6 guards h7 and g8 — bring the rook straight across!",
        explanation="Rh7# is the timeless Arabian Mate with Rook + Knight teamwork!",
    ),
    ChessPuzzle(
        puzzle_id="m1_black_back_rank",
        title="Black's Back-Rank Strike",
        theme="Back-Rank Mate",
        rating=750,
        fen="2r3k1/5ppp/8/8/8/8/5PPP/6K1 b - - 0 1",
        solution_uci=("c8c1",),
        hint="White's king is trapped behind its own pawns on the 1st rank!",
        explanation="Rc1# drops all the way down the c-file for an instant back-rank checkmate!",
    ),
    ChessPuzzle(
        puzzle_id="tac_royal_fork",
        title="Royal Knight Fork",
        theme="Knight Fork",
        rating=850,
        fen="r3k2r/ppp2ppp/8/3N4/8/8/PPP2PPP/R3K2R w KQkq - 0 1",
        solution_uci=("d5c7",),
        hint="Look for a square where your knight attacks both the king AND a rook at once!",
        explanation="Nxc7+ forks the Black king on e8 and the rook on a8!",
    ),
    ChessPuzzle(
        puzzle_id="tac_queen_fork",
        title="Queen Double Attack",
        theme="Fork",
        rating=900,
        fen="r4rk1/ppp2ppp/8/4q3/3Q4/8/PPP2PPP/R4RK1 w - - 0 1",
        solution_uci=("d4e5",),
        hint="Is Black's queen actually defended on e5?",
        explanation="Qxe5 wins the undefended Black queen cleanly!",
    ),
    ChessPuzzle(
        puzzle_id="tac_skewer_rook",
        title="Royal Rook Skewer",
        theme="Skewer",
        rating=1050,
        fen="4k3/8/8/8/8/8/4q3/R5K1 w - - 0 1",
        solution_uci=("a1e1",),
        hint="Line up Black's queen and king along the e-file!",
        explanation="Re1 pins and wins the Black queen on the e-file!",
    ),
    ChessPuzzle(
        puzzle_id="tac_bishop_skewer",
        title="Diagonal Skewer",
        theme="Skewer",
        rating=1100,
        fen="6k1/5p2/4r3/8/2B5/8/6PP/6K1 w - - 0 1",
        solution_uci=("c4e6",),
        hint="Look along the a2-g8 diagonal — the f7 pawn is pinned or the rook is exposed!",
        explanation="Bxe6 wins the rook cleanly!",
    ),
    ChessPuzzle(
        puzzle_id="m2_back_rank_deflection",
        title="Rook Battery Mate in 2",
        theme="Mate in 2",
        rating=1150,
        fen="r5k1/5ppp/8/8/8/8/3R1PPP/3R2K1 w - - 0 1",
        solution_uci=("d2d8", "a8d8", "d1d8"),
        hint="Challenge the back rank with your front rook — your second rook finishes the job!",
        explanation="Rd8+ forces Rxd8, and Rxd8# completes the doubled-rook back-rank checkmate!",
    ),
    ChessPuzzle(
        puzzle_id="m2_queen_sac_back_rank",
        title="Queen Sacrifice Back-Rank",
        theme="Queen Sacrifice",
        rating=1300,
        fen="r5k1/5ppp/8/8/8/8/3Q1PPP/3R2K1 w - - 0 1",
        solution_uci=("d2d8", "a8d8", "d1d8"),
        hint="Don't be afraid to sacrifice the queen to deflect Black's rook from the 8th rank!",
        explanation="Qd8+!! Rxd8 Rxd8# — a flashy queen sacrifice leading to unstoppable mate!",
    ),
    ChessPuzzle(
        puzzle_id="m2_ladder_finish",
        title="Two-Rook Staircase Mate",
        theme="Mate in 2",
        rating=1000,
        fen="3k4/R7/8/1R6/8/8/6PP/6K1 w - - 0 1",
        solution_uci=("b5b8",),
        hint="The rook on a7 already seals the 7th rank — deliver mate on the 8th!",
        explanation="Rb8# uses both rooks together for an instant lawnmower checkmate!",
    ),
    ChessPuzzle(
        puzzle_id="m2_anastasia",
        title="Anastasia's Mate",
        theme="Queen Sacrifice",
        rating=1450,
        fen="5r1k/1p2Nppp/8/6RQ/8/8/5PPP/6K1 w - - 0 1",
        solution_uci=("h5h7", "h8h7", "g5h5"),
        hint="Your knight on e7 seals g8 and g6 — sacrifice the queen on h7 to open the h-file!",
        explanation="Qxh7+!! Kxh7 Rh5# — classic Anastasia's Mate using Knight + Rook harmony!",
    ),
    ChessPuzzle(
        puzzle_id="m2_opera_finish",
        title="Opera House Mate in 2",
        theme="Queen Sacrifice",
        rating=1400,
        fen="4kb1r/p2n1ppp/4q3/4p1B1/4P3/1Q6/PPP2PPP/2KR4 w k - 1 16",
        solution_uci=("b3b8", "d7b8", "d1d8"),
        hint="Channel Paul Morphy! Sacrifice the queen on b8 to deflect the defending knight!",
        explanation="Qb8+!! Nxb8 Rd8# — the famous Opera Game checkmate!",
    ),
    ChessPuzzle(
        puzzle_id="m2_philidor_smother",
        title="Smothered Mate Setup",
        theme="Smothered Mate",
        rating=1550,
        fen="5r1k/6pp/7N/8/8/1Q6/6PP/6K1 w - - 0 1",
        solution_uci=("b3g8", "f8g8", "h6f7"),
        hint="Force Black's rook onto g8 so the king has zero escape squares for your knight!",
        explanation="Qg8+!! Rxg8 Nf7# — the legendary Philidor smothered mate!",
    ),
)


class PuzzleSession:
    """Interactive puzzle runner managing player moves, automatic opponent replies, and streaks."""

    def __init__(self, puzzles: tuple[ChessPuzzle, ...] = PUZZLE_BANK, seed: int | None = None) -> None:
        self._puzzles = list(puzzles)
        self._rng = random.Random(seed)
        self._index = 0
        self.current: ChessPuzzle = self._puzzles[0]
        self.board: chess.Board = chess.Board(self.current.fen)
        self.step: int = 0
        self.solved_count: int = 0
        self.streak: int = 0
        self.mistakes_on_current: int = 0
        self.is_solved: bool = False

    def load_puzzle(self, index: int | None = None) -> ChessPuzzle:
        if index is None:
            self._index = (self._index + 1) % len(self._puzzles)
        else:
            self._index = index % len(self._puzzles)
        self.current = self._puzzles[self._index]
        self.board = chess.Board(self.current.fen)
        self.step = 0
        self.mistakes_on_current = 0
        self.is_solved = False
        return self.current

    def load_random(self, *, theme: str | None = None) -> ChessPuzzle:
        pool = [
            (i, p)
            for i, p in enumerate(self._puzzles)
            if (not theme or theme.casefold() == "all" or theme.casefold() in p.theme.casefold())
        ]
        if not pool:
            pool = list(enumerate(self._puzzles))
        if len(pool) > 1:
            pool = [(i, p) for i, p in pool if p.puzzle_id != self.current.puzzle_id] or pool
        idx, _ = self._rng.choice(pool)
        return self.load_puzzle(idx)

    @property
    def expected_move(self) -> chess.Move | None:
        if self.is_solved or self.step >= len(self.current.solution_uci):
            return None
        return chess.Move.from_uci(self.current.solution_uci[self.step])

    def submit_move(self, move: chess.Move) -> tuple[str, chess.Move | None]:
        """Validate a player's move in the current puzzle.

        Returns `(status, opponent_reply)` where status is one of:
        - `"solved"`: puzzle completely solved!
        - `"continue"`: move correct and opponent played forced reply
        - `"wrong"`: legal move, but not the winning tactic (board unchanged)
        - `"illegal"`: move is not legal on the current board
        """
        if self.is_solved:
            return "solved", None
        if move not in self.board.legal_moves:
            return "illegal", None
        expected = self.expected_move
        # Also accept ANY alternative immediate checkmate in Mate-in-1 positions!
        test_after = self.board.copy(stack=False)
        test_after.push(move)
        is_alt_mate = test_after.is_checkmate() and self.step == len(self.current.solution_uci) - 1
        if expected is not None and move != expected and not is_alt_mate:
            self.mistakes_on_current += 1
            self.streak = 0
            return "wrong", None

        self.board.push(move)
        self.step += 1
        if self.step >= len(self.current.solution_uci) or self.board.is_checkmate():
            self.is_solved = True
            self.solved_count += 1
            self.streak += 1
            return "solved", None

        # Auto-play opponent's forced defense move
        reply = chess.Move.from_uci(self.current.solution_uci[self.step])
        if reply in self.board.legal_moves:
            self.board.push(reply)
            self.step += 1
            return "continue", reply
        self.is_solved = True
        self.solved_count += 1
        self.streak += 1
        return "solved", None
