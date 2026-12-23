import tempfile
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

import chess
import chess.engine
import chess.pgn

from rooki.chess_understanding import (
    analyze_position_facts,
    detect_move_tactics,
    detect_opening,
    explain_move_human,
)
from rooki.move_selector import DifficultyLevel, MoveSelector, PlayingStyle
from rooki.review import review_game_detailed
from rooki.stockfish_engine import EngineEvaluation, StockfishEngine


class ChessUnderstandingTests(unittest.TestCase):
    def test_opening_detection_identifies_named_lines(self):
        board = chess.Board()
        for uci in ("e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6"):
            board.push_uci(uci)
        opening = detect_opening(board)
        self.assertIsNotNone(opening)
        assert opening is not None
        self.assertIn("Ruy Lopez", opening.name)
        self.assertEqual(opening.eco, "C70")

    def test_tactics_and_human_explanations(self):
        # Classic knight fork on c7 attacking Black king (e8) and rook (a8)
        board = chess.Board("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1")
        move = chess.Move.from_uci("d5c7")
        tags = detect_move_tactics(board, move)
        self.assertIn("fork", tags)
        self.assertIn("check", tags)
        text = explain_move_human(board, move)
        self.assertIn("Nc7+", text)
        self.assertIn("fork", text)

        facts = analyze_position_facts(board)
        self.assertEqual(facts.phase, "endgame")
        self.assertEqual(facts.material_white_pawns, -2)

    def test_evaluation_formatting_always_labels_perspective(self):
        ev_white = EngineEvaluation("e2e4", "e4", 125, 125, None, 14, 10000, ("e4",), (), "Stockfish")
        self.assertEqual(ev_white.formatted_eval, "+1.25 (White)")
        ev_black = EngineEvaluation("e7e5", "e5", -210, 210, None, 14, 10000, ("e5",), (), "Stockfish")
        self.assertEqual(ev_black.formatted_eval, "-2.10 (Black)")
        ev_mate = EngineEvaluation("d1h5", "Qh5#", None, None, 2, 14, 10000, ("Qh5+",), (), "Stockfish")
        self.assertEqual(ev_mate.formatted_eval, "Mate in 2 (White)")
        self.assertEqual(ev_mate.win_chance_white, 1.0)


class StockfishAndMoveSelectorTests(unittest.TestCase):
    def test_stockfish_engine_mocked_analysis_and_crash_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            fake_exe = Path(folder) / "stockfish.exe"
            fake_exe.write_text("bin", encoding="utf-8")

            fake_uci_1 = MagicMock()
            fake_uci_1.id = {"name": "Stockfish Test"}
            fake_uci_1.options = {"Threads": MagicMock(), "Hash": MagicMock(), "Skill Level": MagicMock()}
            fake_uci_1.analyse.side_effect = chess.engine.EngineTerminatedError("simulated crash")

            fake_uci_2 = MagicMock()
            fake_uci_2.id = {"name": "Stockfish Test"}
            fake_uci_2.options = {"Threads": MagicMock(), "Hash": MagicMock(), "Skill Level": MagicMock()}
            fake_uci_2.analyse.return_value = [{
                "pv": [chess.Move.from_uci("e2e4")],
                "score": chess.engine.PovScore(chess.engine.Cp(35), chess.WHITE),
                "depth": 12,
                "nodes": 5000,
            }]

            with patch("chess.engine.SimpleEngine.popen_uci", side_effect=[fake_uci_1, fake_uci_2]):
                eng = StockfishEngine(fake_exe)
                result = eng.analyse(chess.Board(), movetime_ms=100)
                eng.close()
            self.assertEqual(result.best_move_uci, "e2e4")
            self.assertEqual(result.cp_white, 35)
            self.assertEqual(result.formatted_eval, "+0.35 (White)")

    def test_move_selector_all_styles_and_difficulties_return_legal_moves_without_stockfish(self):
        board = chess.Board()
        for style in PlayingStyle:
            selector = MoveSelector(style=style, engine=None, seed=7)
            selected = selector.select_move(board)
            self.assertIn(selected.move, board.legal_moves)
            self.assertTrue(selected.explanation)
        for diff in DifficultyLevel:
            selector = MoveSelector(style=PlayingStyle.CASUAL, difficulty=diff, engine=None, seed=7)
            selected = selector.select_move(board)
            self.assertIn(selected.move, board.legal_moves)
            self.assertTrue(diff.label)

    def test_detailed_review_works_with_local_fallback(self):
        board = chess.Board()
        for uci in ("e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"):
            board.push_uci(uci)
        pgn = str(chess.pgn.Game.from_board(board))
        review = review_game_detailed(pgn, stockfish_path=Path("nonexistent_sf_binary.exe"))
        self.assertIn("Italian Game", review.opening_name)
        self.assertEqual(review.total_plies, 6)
        self.assertTrue(review.lessons)


if __name__ == "__main__":
    unittest.main()
